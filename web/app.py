"""FastAPI 入口：选/传一批告警 → 跑完整处置链 → 返回可展示的报告。

只读服务：没有确认告警、处置、发送通告的接口。所有结论都来自
src/orchestration/hierarchical_flow.run_batch，与 `python3 run.py` 完全一致。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from src.orchestration import registry
from web import service

STATIC_DIR = Path(__file__).resolve().parent / "static"

# 请求体上限：4C4G 小机器，防止超大 JSON 拖垮进程
MAX_BODY_BYTES = 8 * 1024 * 1024


class AnalyzeRequest(BaseModel):
    """二选一：服务器已有批次，或前端上传/粘贴的批次文档。"""

    batch: str | None = Field(default=None, description="data/alerts 下的相对路径，如 batch-001.json")
    document: dict[str, Any] | None = Field(default=None, description="完整的告警批次 JSON")


def create_app() -> FastAPI:
    app = FastAPI(
        title="网络告警与故障处置 · Web 控制台",
        description="六 agent 层级编排的只读展示层：只给建议，不执行任何处置动作。",
        version="1.0.0",
    )
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.exception_handler(service.InputError)
    async def _input_error(request: Request, exc: service.InputError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    @app.middleware("http")
    async def _limit_body(request: Request, call_next):  # noqa: ANN001 - 中间件签名固定
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > MAX_BODY_BYTES:
            return JSONResponse(status_code=413, content={"detail": "请求体超过 8MB 上限"})
        return await call_next(request)

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-store"})

    @app.get("/healthz", summary="健康检查（供 systemd/巡检使用）")
    async def healthz() -> dict[str, Any]:
        return {"status": "ok", "agents": len(registry.AGENTS), "action_gate": "human"}

    @app.get("/api/policy", summary="治理规则与 agent 归属")
    async def api_policy() -> dict[str, Any]:
        return service.policy()

    @app.get("/api/batches", summary="仓库内可选的告警批次")
    async def api_batches() -> dict[str, Any]:
        return {"batches": service.list_batches()}

    @app.post("/api/analyze", summary="跑一次完整处置链")
    async def api_analyze(payload: AnalyzeRequest) -> dict[str, Any]:
        return await run_in_threadpool(
            service.analyze, batch_name=payload.batch, document=payload.document
        )

    return app


app = create_app()
