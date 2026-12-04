import json
import pytest
from sqlalchemy import select
from backend.app.services.prompt_testing import _build_llm_test_prompts, create_full_chain_prompt_test_run
from backend.app.models import Asset, GenerationJob, Prompt
from backend.app.schemas import PromptTestRunCreate
from backend.unit_tests.test_clone import db

@pytest.mark.parametrize("code", ["clone-style", "clone-faithful"])
def test_clone_prompt_test_preserves_reference_inputs_and_snapshot(db, monkeypatch, code):
    factory, settings, owner = db
    with factory() as session:
        ref = Asset(id="reference", user_id=owner, original_name="ref.png",mime_type="image/png",
                    file_path="reference.png",url="/ref",width=600,height=800,byte_size=10,sha256="reference")
        product = Asset(id="product", user_id=owner, original_name="product.png",mime_type="image/png",
                    file_path="product.png",url="/product",width=600,height=600,byte_size=10,sha256="product")
        session.add_all([ref,product]);session.flush()
        prompt = session.scalar(select(Prompt).where(Prompt.code==code))
        inputs = dict(asset_ids=[ref.id],product_asset_ids=[product.id],aspect_ratio="reference",
                      output_language="无文字",extra_requirements="test instruction",model_preference="quality")
        system, user, response_format = _build_llm_test_prompts(prompt,"snapshot {{product_image_count}}",inputs,[ref,product])
        assert system.startswith("snapshot 1") and "无文字" in system
        assert json.loads(user.split("：",1)[1])["aspect_ratio"]=="3:4"
        assert response_format is None
        def create(session, data, *, user_id, admin_test=False):
            assert admin_test and user_id==owner
            assert data.clone_mode==code.removeprefix("clone-")
            assert data.reference_asset_ids==["reference"] and data.product_asset_ids==["product"]
            job=GenerationJob(user_id=owner,count=1,asset_ids_json="[]",prompt_version_id=prompt.active_version_id,workflow_version_id="test-workflow",params_json=json.dumps({**data.model_dump(),"business_type":"clone"}))
            session.add(job);session.flush()
            return job
        monkeypatch.setattr("backend.app.services.clone_creation.create_clone_job_record",create)
        run,schedule=create_full_chain_prompt_test_run(session,prompt,PromptTestRunCreate(
            test_type="full_chain",prompt_content="edited clone prompt snapshot",inputs=inputs),settings)
        job=session.get(GenerationJob,schedule[1])
        assert schedule[0]=="clone" and job.is_admin_test
        assert json.loads(job.params_json)["_admin_prompt_content"]=="edited clone prompt snapshot"
        assert run.related_job_type=="generation"



import asyncio

def test_clone_llm_test_analyzes_each_reference_separately(db, monkeypatch):
    from backend.app.services.prompt_testing import _run_llm_test, create_prompt_test_run_record
    factory, settings, owner = db
    with factory() as session:
        for ident in ("first","second","product"):
            session.add(Asset(id=ident,user_id=owner,original_name=ident+".png",mime_type="image/png",
                file_path=ident+".png",url="/"+ident,width=600,height=800,byte_size=10,sha256=ident))
        session.flush()
        prompt=session.scalar(select(Prompt).where(Prompt.code=="clone-style"))
        inputs=dict(asset_ids=["first","second"],product_asset_ids=["product"],aspect_ratio="reference")
        run=create_prompt_test_run_record(prompt,PromptTestRunCreate(test_type="llm_output",
            prompt_content="test clone prompt snapshot",inputs=inputs))
        session.add(run);session.flush()
        calls=[]
        async def analyze(*args, image_paths, **kwargs):
            calls.append(image_paths)
            return "edit instruction "+image_paths[0], type("Provider",(),{"code":"fake-vision"})()
        monkeypatch.setattr("backend.app.services.prompt_testing._enabled_provider",lambda *args: object())
        monkeypatch.setattr("backend.app.services.prompt_testing._call_llm_with_fallback",analyze)
        asyncio.run(_run_llm_test(session,run,prompt,inputs,None))
        assert calls==[["first.png","product.png"],["second.png","product.png"]]
        assert run.status=="succeeded"
        assert [item["reference_asset_id"] for item in json.loads(run.parsed_output_json)["items"]]==["first","second"]
