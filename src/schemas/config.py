from pydantic import BaseModel, ConfigDict, model_validator

from src.database.mysql import AlgorithmType
from src.utils.algorithm_registry import algorithm_registry

from .common import MetadataMixin, PaginationList, TimestampMixin

ConfigContent = algorithm_registry.config_content_pydantic_union()


class ConfigFields(BaseModel, MetadataMixin):
    model_config = ConfigDict(from_attributes=True)

    type: AlgorithmType
    content: ConfigContent


class ConfigItem(ConfigFields, TimestampMixin):
    id: str

    @model_validator(mode="after")
    def check_types_match(self):
        if self.type != self.content.type:
            raise ValueError(
                f"type '{self.type}' does not match content type '{self.content.type}'"
            )
        return self


class ConfigItemWithOwnerInfo(ConfigItem):
    owner_id: str
    owner_name: str


ConfigList = PaginationList[ConfigItem]
ConfigWithOwnerInfoList = PaginationList[ConfigItemWithOwnerInfo]
