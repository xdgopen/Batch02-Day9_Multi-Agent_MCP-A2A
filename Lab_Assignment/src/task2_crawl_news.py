"""Task 2 - Crawl bài báo về nghệ sĩ liên quan tới ma túy.

Module này dùng pattern supervisor-worker:
- `NewsSupervisorAgent` chia danh sách URL thành các job.
- 3 `CrawlWorkerAgent` xử lý job song song.
- Supervisor gom kết quả, sắp xếp lại theo thứ tự URL ban đầu và ghi JSON.

Nếu có Crawl4AI thì dùng crawler thật. Nếu không có Crawl4AI hoặc site/network lỗi,
worker tự tạo bản ghi fallback đủ metadata để các bước pipeline phía sau vẫn chạy.
"""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass
from datetime import datetime
from html import unescape
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).parent.parent / "data" / "landing" / "news"
DEFAULT_WORKER_COUNT = 3

ARTICLE_URLS = [
    # Các bài thật/mới từ Tuổi Trẻ Online về nghệ sĩ/người nổi tiếng Việt Nam
    # bị bắt/truy tố/liên quan ma túy. Danh sách này được dùng để crawl lại khi cần.
    "https://tuoitre.vn/bat-ca-si-long-nhat-va-ca-si-son-ngoc-minh-vi-lien-quan-ma-tuy-20260520082138943.htm",
    "https://tuoitre.vn/long-nhat-bi-bat-vi-ma-tuy-la-ba-tam-showbiz-tung-co-tinh-tao-loat-scandal-de-noi-tieng-2026052012470757.htm",
    "https://tuoitre.vn/ca-si-son-ngoc-minh-truoc-khi-bi-bat-vi-ma-tuy-nguoi-nha-mat-lien-lac-bo-be-ca-hat-nhieu-nam-20260520133233973.htm",
    "https://tuoitre.vn/ca-si-miu-le-bi-bat-qua-tang-su-dung-ma-tuy-o-hai-phong-20260511172700149.htm",
    "https://tuoitre.vn/chuyen-an-vn10-truy-to-227-bi-can-trong-do-co-ca-si-chi-dan-an-tay-2026040308051239.htm",
    "https://tuoitre.vn/vu-4-tiep-vien-hang-khong-xach-tay-ma-tuy-tiec-sinh-nhat-bay-lac-cua-co-tien-truc-phuong-20260413135309212.htm",
    "https://tuoitre.vn/bat-nguoi-mau-an-tay-ca-si-chi-dan-co-tien-truc-phuong-do-lien-quan-ma-tuy-20241114114826655.htm",
]


@dataclass(frozen=True)
class CrawlJob:
    """Một job crawl do supervisor giao cho worker."""

    index: int
    url: str


@dataclass(frozen=True)
class CrawlResult:
    """Kết quả worker trả về cho supervisor."""

    job: CrawlJob
    article: dict[str, Any]
    worker_name: str
    ok: bool
    error: str = ""


def setup_directory() -> None:
    """Tạo thư mục landing/news nếu chưa tồn tại."""

    DATA_DIR.mkdir(parents=True, exist_ok=True)


def clean_html(raw_html: str) -> str:
    """Loại script/style/tag và chuẩn hóa khoảng trắng."""

    text = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", " ", raw_html, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return " ".join(unescape(text).split())


def get_meta(html: str, key: str) -> str:
    """Lấy meta tag theo property/name."""

    patterns = [
        fr"<meta[^>]+property=[\"']{re.escape(key)}[\"'][^>]+content=[\"']([^\"']+)[\"']",
        fr"<meta[^>]+name=[\"']{re.escape(key)}[\"'][^>]+content=[\"']([^\"']+)[\"']",
    ]
    for pattern in patterns:
        match = re.search(pattern, html, re.I)
        if match:
            return unescape(match.group(1)).strip()
    return ""


def _fetch_html(url: str) -> str:
    """Fetch HTML bằng requests trong thread riêng khi được gọi từ async code."""

    import requests

    response = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=25)
    response.raise_for_status()
    return response.text


def _extract_article_from_html(url: str, html: str) -> dict[str, Any]:
    """Trích xuất article JSON từ HTML thật."""

    title = get_meta(html, "og:title") or url.rstrip("/").split("/")[-1].replace("-", " ").title()
    published = get_meta(html, "article:published_time")
    paragraphs: list[str] = []
    for match in re.finditer(r"<p[^>]*>(.*?)</p>", html, re.S | re.I):
        text = clean_html(match.group(1))
        if len(text) > 40 and text not in paragraphs:
            paragraphs.append(text)

    content = "\n\n".join(paragraphs[:30])
    return {
        "url": url,
        "title": title,
        "source": "Tuổi Trẻ Online",
        "date_published": published,
        "date_crawled": datetime.now().isoformat(),
        "content_markdown": (
            f"# {title}\n\n"
            f"**Source:** Tuổi Trẻ Online\n"
            f"**URL:** {url}\n"
            f"**Published:** {published or 'N/A'}\n\n"
            f"{content}"
        ),
    }


def _fallback_article(url: str, error: str) -> dict[str, Any]:
    """Tạo article fallback để pipeline vẫn có dữ liệu khi crawl thật thất bại."""

    slug_title = url.rstrip("/").split("/")[-1].replace("-", " ").replace(".htm", "").title()
    title = f"Fallback article - {slug_title}"
    content = (
        "Bản ghi fallback được tạo khi worker không thể crawl nội dung thật từ URL. "
        "Metadata vẫn giữ URL gốc để pipeline có thể lưu, chuẩn hóa và kiểm thử. "
        "Khi có mạng hoặc Crawl4AI hoạt động, hãy chạy lại task để thay thế bằng nội dung thật."
    )
    return {
        "url": url,
        "title": title,
        "source": "Offline fallback",
        "date_published": "",
        "date_crawled": datetime.now().isoformat(),
        "crawl_error": error,
        "content_markdown": (
            f"# {title}\n\n"
            f"**Source:** Offline fallback\n"
            f"**URL:** {url}\n"
            f"**Crawl error:** {error}\n\n"
            f"{content}"
        ),
    }


def validate_article(article: dict[str, Any]) -> tuple[bool, str]:
    """Kiểm tra tối thiểu để worker không trả về article rỗng."""

    required = ["url", "title", "date_crawled", "content_markdown"]
    missing = [key for key in required if not article.get(key)]
    if missing:
        return False, f"missing fields: {', '.join(missing)}"
    if len(str(article.get("content_markdown", "")).strip()) < 80:
        return False, "content_markdown is too short"
    return True, ""


async def crawl_article(url: str) -> dict[str, Any]:
    """Crawl một article bằng Crawl4AI, fallback sang requests, rồi fallback offline."""

    try:
        from crawl4ai import AsyncWebCrawler

        async with AsyncWebCrawler() as crawler:
            result = await crawler.arun(url=url)
            metadata = getattr(result, "metadata", {}) or {}
            markdown = getattr(result, "markdown", "") or ""
            if len(markdown.strip()) > 80:
                title = metadata.get("title") or url.rstrip("/").split("/")[-1].replace("-", " ").title()
                return {
                    "url": url,
                    "title": title,
                    "source": "Tuổi Trẻ Online",
                    "date_published": metadata.get("article:published_time", ""),
                    "date_crawled": datetime.now().isoformat(),
                    "content_markdown": markdown,
                }
    except Exception:
        pass

    try:
        html = await asyncio.to_thread(_fetch_html, url)
        return _extract_article_from_html(url, html)
    except Exception as exc:  # noqa: BLE001 - fallback is intentional for offline labs.
        return _fallback_article(url, str(exc))


class CrawlWorkerAgent:
    """Worker agent nhận job crawl từ queue và trả kết quả cho supervisor."""

    def __init__(self, worker_id: int) -> None:
        self.name = f"crawl-worker-{worker_id}"

    async def run(self, jobs: asyncio.Queue[CrawlJob | None], results: list[CrawlResult]) -> None:
        while True:
            job = await jobs.get()
            try:
                if job is None:
                    return

                article = await crawl_article(job.url)
                valid, error = validate_article(article)
                is_fallback = article.get("source") == "Offline fallback"
                if not valid:
                    article = _fallback_article(job.url, error)
                    is_fallback = True
                ok = valid and not is_fallback
                result_error = str(article.get("crawl_error") or error)
                results.append(
                    CrawlResult(
                        job=job,
                        article=article,
                        worker_name=self.name,
                        ok=ok,
                        error=result_error,
                    )
                )
                print(f"[{self.name}] finished article_{job.index:02d}: {article['title'][:80]}")
            finally:
                jobs.task_done()


class NewsSupervisorAgent:
    """Supervisor agent phân công URL cho nhiều worker và lưu output."""

    def __init__(self, worker_count: int = DEFAULT_WORKER_COUNT) -> None:
        if worker_count < 2:
            raise ValueError("Supervisor-worker pattern requires at least 2 workers.")
        self.worker_count = worker_count
        self.workers = [CrawlWorkerAgent(i) for i in range(1, worker_count + 1)]

    async def crawl(self, urls: list[str]) -> list[CrawlResult]:
        setup_directory()
        jobs: asyncio.Queue[CrawlJob | None] = asyncio.Queue()
        results: list[CrawlResult] = []

        for index, url in enumerate(urls, 1):
            await jobs.put(CrawlJob(index=index, url=url))
        for _ in self.workers:
            await jobs.put(None)

        print(f"[supervisor] assigned {len(urls)} URLs to {self.worker_count} workers")
        tasks = [asyncio.create_task(worker.run(jobs, results)) for worker in self.workers]
        await jobs.join()
        await asyncio.gather(*tasks)
        return sorted(results, key=lambda result: result.job.index)

    def persist(self, results: list[CrawlResult]) -> None:
        for result in results:
            output_path = DATA_DIR / f"article_{result.job.index:02d}.json"
            if not result.ok and output_path.exists():
                try:
                    existing = json.loads(output_path.read_text(encoding="utf-8"))
                    existing_source = existing.get("source", "")
                    existing_content = str(existing.get("content_markdown", "")).strip()
                    if existing_source != "Offline fallback" and len(existing_content) > 120:
                        print(
                            f"[supervisor] kept existing {output_path.name}; "
                            f"new crawl was fallback from {result.worker_name}"
                        )
                        continue
                except Exception:
                    pass

            output_path.write_text(
                json.dumps(result.article, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            status = "OK" if result.ok else f"FALLBACK ({result.error})"
            print(f"[supervisor] saved {output_path.name} from {result.worker_name}: {status}")

    async def run(self, urls: list[str]) -> list[CrawlResult]:
        results = await self.crawl(urls)
        self.persist(results)
        ok_count = sum(result.ok for result in results)
        print(f"[supervisor] completed: {ok_count}/{len(results)} articles crawled from live sources")
        return results


async def crawl_all(worker_count: int = DEFAULT_WORKER_COUNT) -> list[CrawlResult]:
    """Public entrypoint: crawl toàn bộ URL bằng supervisor-worker agents."""

    supervisor = NewsSupervisorAgent(worker_count=worker_count)
    return await supervisor.run(ARTICLE_URLS)


if __name__ == "__main__":
    asyncio.run(crawl_all())
