from pydantic import BaseModel, Field, model_validator
from typing import Literal
import re

class CloneCreate(BaseModel):
    import_id: str | None = None
    import_ids: list[str] = Field(default_factory=list)
    reference_asset_ids: list[str] = Field(min_length=1)
    product_asset_id: str | None = None
    product_asset_ids: list[str] = Field(default_factory=list, max_length=3)
    clone_mode: Literal["style", "faithful"] = "faithful"
    output_language: str = Field(default="保持原文", min_length=1, max_length=80)
    aspect_ratio: Literal["reference", "1:1", "3:4", "9:16", "16:9", "970:600", "1464:600", "600:450"] = "1:1"
    model_preference: Literal["speed", "quality"] = "speed"
    selling_points: str = Field(default="", max_length=4000)
    extra_requirements: str = Field(default="", max_length=4000)

    @model_validator(mode="after")
    def validate_inputs(self):
        if not self.import_ids and self.import_id: self.import_ids = [self.import_id]
        if not self.import_ids: raise ValueError("请选择已解析的参考链接")
        if not self.product_asset_ids and self.product_asset_id: self.product_asset_ids = [self.product_asset_id]
        if len(self.product_asset_ids) > 3 or len(set(self.product_asset_ids)) != len(self.product_asset_ids): raise ValueError("商品原图最多三张且不能重复")
        self.output_language = self.output_language.strip()
        if not self.output_language: raise ValueError("请填写目标语言")
        if len(set(self.reference_asset_ids)) != len(self.reference_asset_ids): raise ValueError("参考图片不能重复")
        if self.output_language == "无文字" and re.search(r"(?:保留|保持).{0,10}(?:文字|文案|原文)|(?:文字|文案|原文).{0,8}(?:不变|保留)", self.extra_requirements):
            raise ValueError("无文字与保留版面文字的要求冲突，请调整后重试")
        return self
