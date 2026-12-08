"""API 路由包（P2-5）。

每个子模块只暴露 `create_router(ctx, ...)`，由 `wequota.app.create_app()` 统一装配，
保持 URL 与响应结构不变。
"""

from .deps import AppContext

__all__ = ["AppContext"]
