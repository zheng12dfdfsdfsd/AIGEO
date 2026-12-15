"""1.6.0 契约占位路由。

平台 v2 的业务路由与 Worker 尚未实现。为了让「``app.openapi()`` 的 operation 集合
与 ``contracts/openapi.yaml`` 完全相等」这条契约守卫可执行，这里按契约注册占位端点：

- 只声明方法与路径，返回 501，不读写数据库、不调用外部服务、不产生副作用；
- 实现真实逻辑时删除对应函数，在正式路由模块注册同方法同路径的端点；
- 占位端点不参与 E2E，前端在功能上线前不展示入口。
"""

from __future__ import annotations

from fastapi import APIRouter, Response
from starlette import status

router = APIRouter(tags=["contract"])


def _pending() -> Response:
    return Response(status_code=status.HTTP_501_NOT_IMPLEMENTED)


@router.get("/alerts/{alertId}/deliveries", status_code=status.HTTP_501_NOT_IMPLEMENTED)
def list_alert_deliveries(alertId: str) -> Response:  # noqa: N803 - 与契约参数名一致
    return _pending()


@router.get("/alert-channels", status_code=status.HTTP_501_NOT_IMPLEMENTED)
def list_alert_channels() -> Response:
    return _pending()


@router.post("/alert-channels", status_code=status.HTTP_501_NOT_IMPLEMENTED)
def create_alert_channel() -> Response:
    return _pending()


@router.patch("/alert-channels/{channelId}", status_code=status.HTTP_501_NOT_IMPLEMENTED)
def update_alert_channel(channelId: str) -> Response:  # noqa: N803
    return _pending()


@router.delete("/alert-channels/{channelId}", status_code=status.HTTP_501_NOT_IMPLEMENTED)
def delete_alert_channel(channelId: str) -> Response:  # noqa: N803
    return _pending()


@router.post("/alert-channels/{channelId}/test", status_code=status.HTTP_501_NOT_IMPLEMENTED)
def test_alert_channel(channelId: str) -> Response:  # noqa: N803
    return _pending()


@router.post("/sites/{siteId}/static-generate", status_code=status.HTTP_501_NOT_IMPLEMENTED)
def generate_site_artifacts(siteId: str) -> Response:  # noqa: N803
    return _pending()


@router.get("/sites/{siteId}/artifacts", status_code=status.HTTP_501_NOT_IMPLEMENTED)
def list_site_artifacts(siteId: str) -> Response:  # noqa: N803
    return _pending()


@router.get("/artifacts/{artifactId}", status_code=status.HTTP_501_NOT_IMPLEMENTED)
def get_artifact(artifactId: str) -> Response:  # noqa: N803
    return _pending()


@router.get("/artifacts/{artifactId}/download", status_code=status.HTTP_501_NOT_IMPLEMENTED)
def download_artifact(artifactId: str) -> Response:  # noqa: N803
    return _pending()


@router.get(
    "/measurement/question-sets/{questionSetId}/trend",
    status_code=status.HTTP_501_NOT_IMPLEMENTED,
)
def get_question_set_trend(questionSetId: str) -> Response:  # noqa: N803
    return _pending()


@router.get("/indexing/artifacts/download", status_code=status.HTTP_501_NOT_IMPLEMENTED)
def download_indexing_artifacts(site_url: str) -> Response:
    return _pending()
