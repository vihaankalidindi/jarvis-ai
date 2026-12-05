import os
import re
from dataclasses import dataclass

import httpx

CLOUD_MODEL = "gemini-3.1-flash-lite"
KEY_LOOKUP_URL = "https://apikeys.googleapis.com/v2/keys:lookupKey"
BILLING_URL = "https://cloudbilling.googleapis.com/v1/projects/{project}/billingInfo"
GENERATE_URL = (
    f"https://generativelanguage.googleapis.com/v1beta/models/{CLOUD_MODEL}:generateContent"
)
PROJECT_PARENT = re.compile(r"projects/([0-9]+)/locations/global")


@dataclass(frozen=True)
class FreeCloudConfig:
    key: str
    verifier_token: str

    @classmethod
    def from_environment(cls) -> "FreeCloudConfig | None":
        key = os.environ.get("JARVIS_GEMINI_API_KEY")
        token = os.environ.get("JARVIS_GOOGLE_VERIFIER_TOKEN")
        return cls(key, token) if key and token else None


async def free_answer(
    client: httpx.AsyncClient, config: FreeCloudConfig, prompt: str
) -> str | None:
    """Send the prompt only after verifying the key's project has no billing account."""
    authorization = {"Authorization": f"Bearer {config.verifier_token}"}
    try:
        lookup = await client.get(KEY_LOOKUP_URL, params={"keyString": config.key}, headers=authorization)
        lookup.raise_for_status()
        parent = PROJECT_PARENT.fullmatch(lookup.json().get("parent", ""))
        if parent is None:
            return None
        billing_info = await client.get(
            BILLING_URL.format(project=parent.group(1)), headers=authorization,
        )
        billing_info.raise_for_status()
        billing = billing_info.json()
        if billing.get("billingEnabled") is not False or billing.get("billingAccountName", "") != "":
            return None

        response = await client.post(
            GENERATE_URL,
            headers={"x-goog-api-key": config.key},
            json={"contents": [{"parts": [{"text": prompt}]}]},
        )
        response.raise_for_status()
        parts = response.json()["candidates"][0]["content"]["parts"]
        return "".join(part.get("text", "") for part in parts if not part.get("thought")) or None
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, AttributeError):
        return None
