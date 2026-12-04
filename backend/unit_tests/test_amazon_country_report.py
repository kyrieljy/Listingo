import pytest
from scripts.amazon_country_report import country_report,controlled_rejection


def row(ident,status='succeeded',code=None,stages=None):
    return dict(id=ident,url='https://www.amazon.co.uk/dp/'+ident,status=status,error_code=code,
        image_count=1 if status in {'succeeded','partial_failed'} else 0,elapsed_seconds=1,
        images=[{'sha256':'one'}] if status in {'succeeded','partial_failed'} else [],
        parser_metadata={'images':[{'identity':'one','region':'gallery'}] if status in {'succeeded','partial_failed'} else [],'stages':stages or []})


def report(date,rows,**kwargs):return dict(created_at=date,implementation_sha256='a'*64,cache_enabled=False,cases=rows,**kwargs)


def test_report_keeps_rejections_in_rates_and_partial_results_visible():
    manifest=[{'id':'a','url':'https://www.amazon.co.uk/dp/a'},{'id':'b','url':'https://www.amazon.co.uk/dp/b'}]
    data=country_report(manifest,[report('one',[row('a'),row('b','failed','NOT_FOUND')]),report('two',[row('a','partial_failed','PARTIAL_IMPORT'),row('b','failed','NOT_FOUND')])])['countries']['amazon_uk']
    assert data['counts']['runs']==4 and data['all_inputs_usable_rate']==50
    assert data['complete_all_input_rate']==25
    assert data['controlled_rejections']==2
    assert data['first_pass_valid_repeat_complete_rate']==50
    assert data['unexpected_failures']==[{'id':'a','status':'partial_failed','error_code':'PARTIAL_IMPORT','image_count':1}]
    assert not data['formal_quality_acceptance']


def test_download_network_failure_is_not_relabelled_as_safe_size_rejection():
    assert not controlled_rejection(row('a','failed','DOWNLOAD_FAILED',[{'stage':'download','failed_count':1,'valid_count':0}]))
    assert controlled_rejection(row('a','failed','DOWNLOAD_FAILED',[{'stage':'filter','reason':'BELOW_SIZE'},{'stage':'download','failed_count':0,'valid_count':0}]))


def test_report_rejects_mixed_implementations_and_cached_rounds():
    manifest=[{'id':'a','url':'https://www.amazon.co.uk/dp/a'}]
    a,b=report('one',[row('a')]),report('two',[row('a')]);b['implementation_sha256']='b'*64
    with pytest.raises(ValueError,match='Mixed'):country_report(manifest,[a,b])
    a['cache_enabled']=True
    with pytest.raises(ValueError,match='Cached'):country_report(manifest,[a])
