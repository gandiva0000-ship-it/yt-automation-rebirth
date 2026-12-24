"""Modular free-first AI image providers and automatic fallback router."""

from __future__ import annotations

import base64
import logging
import time
from pathlib import Path
from urllib.parse import quote

import httpx
from PIL import Image

from agents.schemas import GeneratedImage, HindiScript
from providers.image.base import ImageGenResult, ImageProvider, save_vertical_frame

logger = logging.getLogger(__name__)

HTTP_HEADERS = {
    "User-Agent": "RebirthOfNalanda/0.1 (https://github.com/gandiva0000-ship-it/yt-automation-rebirth; educational-bot)"
}


class CloudflareImageProvider:
    """Cloudflare Workers AI free tier (10,000 neurons/day, no card required)."""

    name = "cloudflare_workers_ai"

    def __init__(
        self,
        *,
        account_id: str,
        api_token: str,
        model: str = "@cf/black-forest-labs/flux-1-schnell",
    ) -> None:
        self.account_id = account_id.strip()
        self.api_token = api_token.strip()
        self.model = model.strip()

    def is_configured(self) -> bool:
        return bool(self.account_id and self.api_token)

    def generate(
        self,
        *,
        prompt: str,
        negative_prompt: str,
        width: int,
        height: int,
        output_path: Path,
    ) -> ImageGenResult:
        if not self.is_configured():
            raise RuntimeError("Cloudflare Workers AI credentials are not configured.")

        url = f"https://api.cloudflare.com/client/v4/accounts/{self.account_id}/ai/run/{self.model}"
        if "flux" in self.model.lower():
            # Cloudflare flux-1-schnell schema strictly allows only `prompt` and `steps` (1..8)
            payload: dict[str, object] = {
                "prompt": (
                    f"{prompt[:1800]}, vertical portrait 9:16 composition, "
                    "cinematic historical documentary, photorealistic, no text"
                ),
                "steps": 4,
            }
        else:
            payload = {
                "prompt": f"{prompt[:1800]}, vertical portrait 9:16 composition, cinematic historical documentary",
                "negative_prompt": negative_prompt,
                "num_steps": 20,
                "width": 768,
                "height": 1344,
            }

        with httpx.Client(timeout=90.0) as client:
            resp = client.post(
                url,
                headers={"Authorization": f"Bearer {self.api_token}"},
                json=payload,
            )
            resp.raise_for_status()
            ctype = resp.headers.get("content-type", "")
            if "application/json" in ctype:
                body = resp.json()
                b64 = body.get("result", {}).get("image") or body.get("image")
                if not b64:
                    raise RuntimeError(f"Unexpected Cloudflare JSON response keys: {list(body.keys())}")
                raw = base64.b64decode(b64)
            else:
                raw = resp.content

        w, h = save_vertical_frame(raw, output_path, width=width, height=height)
        return ImageGenResult(
            file_path=output_path,
            provider=self.name,
            width=w,
            height=h,
            license_note="AI-generated via Cloudflare Workers AI (flux-1-schnell)",
        )


class AIHordeImageProvider:
    """Free crowdsourced AI Horde cluster (works with anonymous key 0000000000 or free account key)."""

    name = "ai_horde"

    def __init__(
        self,
        *,
        api_key: str = "0000000000",
        models: list[str] | None = None,
        max_wait_sec: float = 120.0,
    ) -> None:
        self.api_key = (api_key or "0000000000").strip()
        self.models = models or ["Flux.1-Schnell fp8 (Compact)", "AlbedoBase XL 3.1", "Deliberate"]
        self.max_wait_sec = max_wait_sec

    def is_configured(self) -> bool:
        return bool(self.api_key)

    def generate(
        self,
        *,
        prompt: str,
        negative_prompt: str,
        width: int,
        height: int,
        output_path: Path,
    ) -> ImageGenResult:
        headers = {
            "apikey": self.api_key,
            "Client-Agent": "RebirthOfNalanda:0.1:github",
            "Content-Type": "application/json",
        }
        # AI Horde dimensions must be multiples of 64; 576x1024 keeps queue fast & native 9:16
        payload = {
            "prompt": f"{prompt} ### {negative_prompt}",
            "params": {
                "width": 576,
                "height": 1024,
                "steps": 12,
                "n": 1,
                "sampler_name": "k_euler",
            },
            "nsfw": False,
            "censor_nsfw": True,
            "models": self.models,
            "r2": True,
        }

        with httpx.Client(timeout=30.0) as client:
            submit = client.post(
                "https://aihorde.net/api/v2/generate/async",
                headers=headers,
                json=payload,
            )
            submit.raise_for_status()
            job_id = submit.json()["id"]

            deadline = time.monotonic() + self.max_wait_sec
            while time.monotonic() < deadline:
                time.sleep(4.0)
                chk = client.get(f"https://aihorde.net/api/v2/generate/check/{job_id}")
                chk.raise_for_status()
                cdata = chk.json()
                if cdata.get("faulted"):
                    raise RuntimeError("AI Horde job faulted.")
                if cdata.get("done"):
                    break
            else:
                raise TimeoutError(f"AI Horde generation timed out after {self.max_wait_sec}s")

            status = client.get(f"https://aihorde.net/api/v2/generate/status/{job_id}")
            status.raise_for_status()
            gens = status.json().get("generations", [])
            if not gens:
                raise RuntimeError("AI Horde returned zero generations.")
            img_ref = gens[0]["img"]
            if str(img_ref).startswith("http"):
                img_resp = client.get(img_ref, timeout=30.0)
                img_resp.raise_for_status()
                raw = img_resp.content
            else:
                raw = base64.b64decode(img_ref)

        w, h = save_vertical_frame(raw, output_path, width=width, height=height)
        return ImageGenResult(
            file_path=output_path,
            provider=self.name,
            width=w,
            height=h,
            license_note="AI-generated via AI Horde (open-weights SDXL/Flux)",
        )


class PollinationsImageProvider:
    """Pollinations image API (uses gen.pollinations.ai when key is set, else legacy endpoint)."""

    name = "pollinations"

    def __init__(self, *, api_key: str = "") -> None:
        self.api_key = api_key.strip()

    def is_configured(self) -> bool:
        return True

    def generate(
        self,
        *,
        prompt: str,
        negative_prompt: str,
        width: int,
        height: int,
        output_path: Path,
    ) -> ImageGenResult:
        encoded = quote(prompt[:420], safe="")
        headers = dict(HTTP_HEADERS)
        if self.api_key:
            url = f"https://gen.pollinations.ai/image/{encoded}?width=768&height=1344&model=flux&nologo=true"
            headers["Authorization"] = f"Bearer {self.api_key}"
        else:
            url = f"https://image.pollinations.ai/prompt/{encoded}?width=768&height=1344&nologo=true&seed=42"

        with httpx.Client(timeout=60.0, follow_redirects=True, headers=headers) as client:
            resp = client.get(url)
            resp.raise_for_status()
            if "image/" not in resp.headers.get("content-type", ""):
                raise RuntimeError(f"Pollinations returned non-image content-type: {resp.headers.get('content-type')}")
            raw = resp.content

        w, h = save_vertical_frame(raw, output_path, width=width, height=height)
        return ImageGenResult(
            file_path=output_path,
            provider=self.name,
            width=w,
            height=h,
            license_note="AI-generated via Pollinations.ai",
        )


class WikimediaArchivalProvider:
    """Free CC/Public-Domain historical photo fallback from Wikimedia Commons."""

    name = "wikimedia_commons"

    FALLBACK_QUERIES = [
        "Nalanda ruins Bihar",
        "Mahabodhi Temple Bodh Gaya",
        "Ancient Indian palm leaf manuscript",
        "Sanchi Stupa",
        "Ajanta Caves",
        "Ellora Kailasa temple",
    ]

    def is_configured(self) -> bool:
        return True

    def generate(
        self,
        *,
        prompt: str,
        negative_prompt: str,
        width: int,
        height: int,
        output_path: Path,
    ) -> ImageGenResult:
        keywords = [w.strip(",.") for w in prompt.split() if len(w) > 4][:4]
        queries = [" ".join(keywords)] if keywords else []
        queries.extend(self.FALLBACK_QUERIES)

        with httpx.Client(timeout=20.0, headers=HTTP_HEADERS, follow_redirects=True) as client:
            for q in queries:
                r = client.get(
                    "https://commons.wikimedia.org/w/api.php",
                    params={
                        "action": "query",
                        "generator": "search",
                        "gsrsearch": q,
                        "gsrnamespace": 6,
                        "gsrlimit": 5,
                        "prop": "imageinfo",
                        "iiprop": "url|mime|size",
                        "format": "json",
                    },
                )
                if r.status_code != 200:
                    continue
                pages = r.json().get("query", {}).get("pages", {})
                for page in pages.values():
                    info = (page.get("imageinfo") or [{}])[0]
                    mime = info.get("mime", "")
                    img_url = info.get("url", "")
                    if mime in ("image/jpeg", "image/png") and img_url:
                        img_resp = client.get(img_url)
                        if img_resp.status_code == 200 and len(img_resp.content) > 20_000:
                            w, h = save_vertical_frame(img_resp.content, output_path, width=width, height=height)
                            return ImageGenResult(
                                file_path=output_path,
                                provider=self.name,
                                width=w,
                                height=h,
                                license_note=f"Wikimedia Commons archival photo ({img_url})",
                            )
        raise RuntimeError("Wikimedia Commons archival fallback failed to retrieve an image.")


class ImageProviderRouter:
    """Tries configured primary AI image provider with automatic fallbacks and disk caching."""

    def __init__(self, providers: list[ImageProvider]) -> None:
        self.providers = [p for p in providers if p.is_configured()]

    def generate_single_image(
        self,
        *,
        prompt: str,
        negative_prompt: str,
        output_path: Path,
        width: int = 1080,
        height: int = 1920,
        force_refresh: bool = False,
        skip_providers: set[str] | None = None,
    ) -> GeneratedImage:
        """Generate a single 9:16 image via the modular fallback chain with optional cache bypass."""
        output_path.parent.mkdir(parents=True, exist_ok=True)
        if not force_refresh and output_path.exists() and output_path.stat().st_size > 10_000:
            with Image.open(output_path) as im:
                w, h = im.size
            if (w, h) == (width, height):
                return GeneratedImage(
                    scene_number=0,
                    file_path=str(output_path),
                    provider="cached",
                    width=w,
                    height=h,
                    license_note="Cached local image",
                )

        last_err: Exception | None = None
        skipped = skip_providers or set()
        candidates = [p for p in self.providers if p.name not in skipped] or self.providers

        for provider in candidates:
            try:
                res = provider.generate(
                    prompt=prompt,
                    negative_prompt=negative_prompt,
                    width=width,
                    height=height,
                    output_path=output_path,
                )
                return GeneratedImage(
                    scene_number=0,
                    file_path=str(res.file_path),
                    provider=res.provider,
                    width=res.width,
                    height=res.height,
                    license_note=res.license_note,
                )
            except Exception as exc:
                last_err = exc
                logger.warning("Image provider %s failed for %s: %s", provider.name, output_path.name, exc)

        raise RuntimeError(f"All image providers failed for {output_path.name}: {last_err}")

    def generate_for_script(
        self,
        script: HindiScript,
        *,
        output_dir: Path,
        width: int = 1080,
        height: int = 1920,
    ) -> list[GeneratedImage]:
        output_dir.mkdir(parents=True, exist_ok=True)
        results: list[GeneratedImage] = []

        for scene in script.scenes:
            img_path = output_dir / f"scene_{scene.scene_number:02d}.png"
            img = self.generate_single_image(
                prompt=scene.visual_prompt_en,
                negative_prompt=scene.negative_prompt_en,
                output_path=img_path,
                width=width,
                height=height,
            )
            img.scene_number = scene.scene_number
            results.append(img)

        return results


def build_default_image_router(
    *,
    preferred_provider: str,
    cloudflare_account_id: str,
    cloudflare_api_token: str,
    cloudflare_model: str,
    ai_horde_api_key: str,
    pollinations_api_key: str,
) -> ImageProviderRouter:
    cf = CloudflareImageProvider(
        account_id=cloudflare_account_id,
        api_token=cloudflare_api_token,
        model=cloudflare_model,
    )
    pollinations = PollinationsImageProvider(api_key=pollinations_api_key)
    horde = AIHordeImageProvider(api_key=ai_horde_api_key)
    wiki = WikimediaArchivalProvider()

    mapping: dict[str, list[ImageProvider]] = {
        "cloudflare": [cf, pollinations, horde, wiki],
        "pollinations": [pollinations, cf, horde, wiki],
        "ai_horde": [horde, pollinations, cf, wiki],
        "wikimedia": [wiki, pollinations, horde],
    }
    ordered = mapping.get(preferred_provider.lower().strip(), [cf, pollinations, horde, wiki])
    return ImageProviderRouter(ordered)
