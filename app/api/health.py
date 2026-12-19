from fastapi import APIRouter, HTTPException, Request

router = APIRouter(
    tags=["System"],
)


@router.get("/health")
async def health() -> dict[str, str]:
    return {
        "status": "ok",
    }


@router.get(
    "/ready",
    responses={
        503: {
            "description": "Service not ready",
        },
    },
)
async def ready(request: Request) -> dict[str, str]:
    if not getattr(request.app.state, "ready", False):
        raise HTTPException(
            status_code=503,
            detail="Service not ready",
        )

    return {
        "status": "ready",
    }