"""通过本机真实 HTTP 接口检查演示新闻，只发送 GET 请求。"""

import argparse
import json
from datetime import datetime
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen

BASE_URL = "http://127.0.0.1:8000"
CARD_FIELDS = {
    "id", "title", "description", "image", "author", "categoryId", "views", "publishTime"
}
DETAIL_FIELDS = CARD_FIELDS | {"content", "sourceName", "sourceUrl"}


class CheckFailedError(RuntimeError):
    """表示网络、响应格式或接口契约检查失败。"""


def require(condition: bool, message: str) -> None:
    """条件不成立时停止检查，避免打印错误的成功结论。"""
    if not condition:
        raise CheckFailedError(message)


def get_json(path: str, params: dict[str, int] | None = None) -> tuple[int, dict]:
    """请求固定本机地址，保留 HTTP 错误状态，不输出完整响应。"""
    url = f"{BASE_URL}{path}"
    if params:
        url += "?" + urlencode(params)
    try:
        try:
            response = urlopen(url, timeout=5)
        except HTTPError as error:
            response = error
        with response:
            status = response.code
            body = json.load(response)
    except (URLError, TimeoutError, OSError, ValueError) as error:
        raise CheckFailedError(f"{path} 无法连接或未返回合法 JSON。") from error
    require(isinstance(body, dict), f"{path} 顶层响应不是 JSON 对象。")
    return status, body


def get_success(path: str, params: dict[str, int] | None = None):
    """核对统一成功响应，并返回 data 字段。"""
    status, body = get_json(path, params)
    require(status == 200 and body.get("code") == 200, f"{path} 未返回成功响应。")
    require("data" in body, f"{path} 缺少 data 字段。")
    return body["data"]


def check_categories(public_id: int, hidden_id: int) -> None:
    """核对专用分类的公开可见性与响应字段。"""
    data = get_success("/api/news/categories")
    require(isinstance(data, list), "分类 data 应为数组。")
    for item in data:
        require(isinstance(item, dict), "分类项应为对象。")
        require(set(item) == {"id", "name", "slug"}, "分类响应字段发生变化。")
    visible = {item["id"]: item["slug"] for item in data}
    require(visible.get(public_id) == "newsmind-demo", "公开演示分类不正确。")
    require(hidden_id not in visible, "停用演示分类不应公开。")
    print("[通过] 分类公开规则与字段")


def check_page(category_id: int, page: int, total: int, size: int, more: bool) -> list:
    """核对一页列表的数量、字段和发布时间格式。"""
    data = get_success(
        "/api/news/list", {"categoryId": category_id, "page": page, "pageSize": 10}
    )
    require(isinstance(data, dict), "列表 data 应为对象。")
    require(set(data) == {"list", "total", "hasMore"}, "分页字段发生变化。")
    require(data["total"] == total, f"第 {page} 页 total 不正确。")
    require(data["hasMore"] is more, f"第 {page} 页 hasMore 不正确。")
    items = data["list"]
    require(isinstance(items, list) and len(items) == size, f"第 {page} 页条数不正确。")
    for item in items:
        require(isinstance(item, dict) and set(item) == CARD_FIELDS, "卡片字段发生变化。")
        require(item["categoryId"] == category_id, "列表混入其他分类新闻。")
        require(isinstance(item["publishTime"], str) and item["publishTime"].endswith("Z"),
                "卡片时间应为 UTC，且以 Z 结束。")
    print(f"[通过] 分类 {category_id} 第 {page} 页，条数 {size}")
    return items


def check_pagination(public_id: int, hidden_id: int) -> set[int]:
    """核对三页数据、跨页去重、稳定排序与停用分类列表。"""
    first = check_page(public_id, 1, 12, 10, True)
    second = check_page(public_id, 2, 12, 2, False)
    check_page(public_id, 3, 12, 0, False)
    check_page(hidden_id, 1, 0, 0, False)
    combined = first + second
    ids = {item["id"] for item in combined}
    require(len(ids) == 12, "相邻分页出现重复 ID。")
    try:
        keys = [(datetime.fromisoformat(item["publishTime"]), item["id"]) for item in combined]
    except (TypeError, ValueError) as error:
        raise CheckFailedError("发布时间无法解析。") from error
    require(keys == sorted(keys, reverse=True), "列表未按发布时间和 ID 降序排列。")
    print("[通过] 跨页去重与稳定排序")
    return ids


def check_details(public_id: int, news_id: int, hidden_ids: list[int]) -> None:
    """核对公开详情、重复读取浏览量和五种隐藏新闻的 404。"""
    detail = get_success("/api/news/detail", {"id": news_id})
    require(isinstance(detail, dict) and set(detail) == DETAIL_FIELDS, "详情字段发生变化。")
    require(detail["id"] == news_id and detail["categoryId"] == public_id, "详情归属不正确。")
    require(isinstance(detail["content"], str) and bool(detail["content"]), "详情正文为空。")
    require(isinstance(detail["publishTime"], str) and detail["publishTime"].endswith("Z"),
            "详情时间应为 UTC，且以 Z 结束。")
    require(isinstance(detail["sourceName"], str) and bool(detail["sourceName"]), "来源名称为空。")
    require(isinstance(detail["sourceUrl"], str) and detail["sourceUrl"].startswith(
        "https://example.invalid/newsmind-demo/v1/"), "不是专用演示新闻。")
    repeated = get_success("/api/news/detail", {"id": news_id})
    require(isinstance(repeated, dict) and repeated.get("views") == detail["views"],
            "重复读取详情不应增加浏览量。")
    print("[通过] 公开详情、来源与只读浏览量")
    expected = {"code": 404, "message": "新闻不存在或不可访问", "data": None}
    for hidden_id in hidden_ids:
        status, body = get_json("/api/news/detail", {"id": hidden_id})
        require(status == 404 and body == expected, f"隐藏新闻 {hidden_id} 未返回固定 404。")
    print("[通过] 五种隐藏新闻均返回固定 404")


def check_invalid_parameters(category_id: int) -> None:
    """核对缺失参数、非法新闻 ID 和非法页码的统一 422。"""
    cases = [
        ("/api/news/detail", None),
        ("/api/news/detail", {"id": 0}),
        ("/api/news/list", {"categoryId": category_id, "page": 0}),
    ]
    expected = {"code": 422, "message": "请求参数不符合要求", "data": None}
    for path, params in cases:
        status, body = get_json(path, params)
        require(status == 422 and body == expected, f"{path} 非法参数未返回固定 422。")
    print("[通过] 非法参数统一返回 422")


def positive_integer(value: str) -> int:
    """限制命令行 ID 在接口允许的正整数范围内。"""
    number = int(value)
    if not 1 <= number <= 2_147_483_647:
        raise argparse.ArgumentTypeError("ID 必须在 1 到 2147483647 之间。")
    return number


def main() -> int:
    """读取实际种子 ID，通过退出码报告回归检查结果。"""
    parser = argparse.ArgumentParser(description="本机演示新闻只读 HTTP 回归检查")
    parser.add_argument("--public-category-id", type=positive_integer, required=True)
    parser.add_argument("--hidden-category-id", type=positive_integer, required=True)
    parser.add_argument("--public-news-id", type=positive_integer, required=True)
    parser.add_argument("--hidden-news-ids", type=positive_integer, nargs=5, required=True)
    args = parser.parse_args()
    try:
        require(args.public_category_id != args.hidden_category_id, "公开与停用分类 ID 不能相同。")
        require(len(set(args.hidden_news_ids)) == 5, "五条隐藏新闻的 ID 必须各不相同。")
        require(args.public_news_id not in args.hidden_news_ids, "公开新闻不能同时是隐藏样本。")
        check_categories(args.public_category_id, args.hidden_category_id)
        public_ids = check_pagination(args.public_category_id, args.hidden_category_id)
        require(args.public_news_id in public_ids, "公开详情 ID 不在演示新闻列表中。")
        check_details(args.public_category_id, args.public_news_id, args.hidden_news_ids)
        check_invalid_parameters(args.public_category_id)
    except CheckFailedError as error:
        print(f"[失败] {error}")
        return 1
    print("新闻查询真实 HTTP 回归检查全部通过。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
