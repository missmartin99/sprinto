"""INPUT (stage 1): pull recent funding news from TechCrunch / Dealroom / Google News RSS."""
import logging
import re
import time
from datetime import datetime, timedelta, timezone

import feedparser

from . import config, mock_data

log = logging.getLogger(__name__)


def fetch_articles(lookback_days: int | None = None) -> list[dict]:
    if config.MOCK_MODE:
        return mock_data.ARTICLES

    days = lookback_days or config.NEWS_LOOKBACK_DAYS
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    articles, seen_links = [], set()
    for source, url in config.RSS_FEEDS.items():
        url = re.sub(r"when:\d+d", f"when:{days}d", url)      # a wider net on later passes
        try:
            feed = feedparser.parse(url, agent=config.USER_AGENT)
        except Exception as e:  # network errors should not kill the run
            log.warning("feed %s failed: %s", source, e)
            continue
        if feed.bozo and not feed.entries:
            log.warning("feed %s returned nothing (%s)", source, getattr(feed, "bozo_exception", ""))
            continue
        for e in feed.entries:
            link = e.get("link")
            if not link or link in seen_links:
                continue
            published = e.get("published_parsed") or e.get("updated_parsed")
            if published and datetime.fromtimestamp(time.mktime(published), timezone.utc) < cutoff:
                continue
            seen_links.add(link)
            articles.append({
                "title": e.get("title", ""),
                "summary": (e.get("summary") or "")[:600],
                "link": link,
                "source": source,
            })
    log.info("collected %d articles", len(articles))
    return articles
