"""全局异常处理器"""

from fastapi import Request, HTTPException
from fastapi.responses import JSONResponse
from loguru import logger
from pydantic import ValidationError

from .middleware import correlation_id_var


async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    """标准化 HTTPException 响应"""
    request_id = correlation_id_var.get()
    logger.warning(
        f"HTTP {exc.status_code}: {exc.detail}",
        request_id=request_id,
        path=request.url.path,
    )
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "success": False,
            "message": str(exc.detail),
            "error_code": f"HTTP_{exc.status_code}",
            "request_id": request_id,
        },
    )


async def validation_exception_handler(request: Request, exc: ValidationError) -> JSONResponse:
    """Pydantic 校验错误标准化"""
    request_id = correlation_id_var.get()
    errors = []
    for error in exc.errors():
        errors.append({
            "field": ".".join(str(loc) for loc in error["loc"]),
            "message": error["msg"],
            "type": error["type"],
        })

    logger.warning(
        "请求参数校验失败",
        request_id=request_id,
        path=request.url.path,
        errors=errors,
    )

    return JSONResponse(
        status_code=422,
        content={
            "success": False,
            "message": "请求参数校验失败",
            "error_code": "VALIDATION_ERROR",
            "request_id": request_id,
            "detail": errors,
        },
    )


async def generic_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """未预期的异常全局兜底"""
    request_id = correlation_id_var.get()
    logger.exception(
        f"未预期的异常: {exc}",
        request_id=request_id,
        path=request.url.path,
    )

    return JSONResponse(
        status_code=500,
        content={
            "success": False,
            "message": "服务器内部错误",
            "error_code": "INTERNAL_ERROR",
            "request_id": request_id,
        },
    )
