"""通用 Schema 与统一成功响应"""

"""
这个文件的职责是存放全局通用的 Pydantic Schema（ApiSchema）和统一成功响应模型（ApiResponse），供各业务模块复用
BaseModel: Pydantic所有模型的基类
ConfigDict: Pydantic v2中用于配置模型行为的字典类型
to_camel: Pydantic 官方提供的别名生成器，把 snake_case 转成 camelCase
"""
from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel


# 基础Schema
class ApiSchema(BaseModel):
    """支持 ORM 读取与驼峰别名的基础 Schema。"""

    model_config = ConfigDict(
        from_attributes=True,  # 允许 Pydantic 从对象属性读取数据
        populate_by_name=True,  # 允许用字段名填充，而不仅限于别名
        alias_generator=to_camel,  # 为所有字段自动生成 camelCase别名
    )


# 泛型统一响应
# class ApiResponse[T] 泛型语法
class ApiResponse[T](ApiSchema):
    """保留数据类型的统一成功响应"""

    code: int = 200
    message: str = "操作成功"
    data: T
