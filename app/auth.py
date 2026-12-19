import asyncio
import os
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import OAuth2AuthorizationCodeBearer
from jwt.exceptions import PyJWKClientConnectionError
from pydantic import BaseModel, ValidationError

ISSUER = "http://localhost:8080/realms/smart-cafe"

OIDC = ISSUER + "/protocol/openid-connect"

ROLES = {
    "waiter",
    "cook",
    "barista",
    "manager",
    "admin",
    "security",
}

oauth = OAuth2AuthorizationCodeBearer(
    authorizationUrl=OIDC + "/auth",
    tokenUrl=OIDC + "/token",
)

keys = jwt.PyJWKClient(
    os.getenv(
        "CAFE_JWKS_URL",
        OIDC + "/certs",
    ),
    timeout=3,
)


class Identity(BaseModel):
    sub: str
    preferred_username: str
    cafe_roles: set[str] = set()


async def identity(
    token: Annotated[str, Depends(oauth)],
) -> Identity:
    try:
        key = await asyncio.to_thread(
            keys.get_signing_key_from_jwt,
            token,
        )

        data = jwt.decode(
            token,
            key.key,
            algorithms=["RS256"],
            audience="smart-cafe-api",
            issuer=ISSUER,
            options={
                "require": [
                    "exp",
                    "iat",
                    "sub",
                ],
            },
        )

        if (
            data.get("azp") != "smart-cafe-swagger"
            or data.get("typ") != "Bearer"
        ):
            raise jwt.InvalidTokenError()

        user = Identity.model_validate(data)

    except PyJWKClientConnectionError as exc:
        raise HTTPException(
            status_code=503,
            detail="Keycloak unavailable",
        ) from exc

    except (jwt.PyJWTError, ValidationError) as exc:
        raise HTTPException(
            status_code=401,
            detail="Invalid token",
            headers={
                "WWW-Authenticate": "Bearer",
            },
        ) from exc

    user.cafe_roles.intersection_update(ROLES)

    if not user.cafe_roles:
        raise HTTPException(
            status_code=403,
            detail="Employee role required",
        )

    return user