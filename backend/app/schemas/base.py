"""通用 Schema 与统一成功响应"""

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel


class ApiSchema(BaseModel):
    """支持 ORM 读取与驼峰别名的基础 Schema。"""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        alias_generator=to_camel,
    )


class ApiResponse[T](ApiSchema):
    """保留数据类型的统一成功响应"""

    code: int = 200
    message: str = "操作成功"
    data: T
