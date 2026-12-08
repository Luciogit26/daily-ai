#!/usr/bin/env python3
"""
Daily Ai — Motore di ingestione, filtro anti-rumore e redazione autonoma.
- Scarica feed RSS/Atom da lab ufficiali, testate tecniche e stampa internazionale/italiana.
- Applica filtro anti-rumore (deduplicazione + filtro AI + filtro semantico Gemini API).
- Redige articoli concisi in italiano tecnico e li inserisce in testa a data/articles.json.
- Aggiorna anche data/releases.json con le ultime MCP & GitHub Releases.
"""

from __future__ import annotations

import email.utils
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
ARTICLES_PATH = DATA_DIR / "articles.json"
SEEN_IDS_PATH = DATA_DIR / "seen_ids.json"
RELEASES_PATH = DATA_DIR / "releases.json"
META_PATH = DATA_DIR / "meta.json"
INDEX_PATH = ROOT_DIR / "index.html"
SITEMAP_PATH = ROOT_DIR / "sitemap.xml"
FEED_PATH = ROOT_DIR / "feed.xml"

SITE_URL = "https://notizie-ai.pages.dev"
SITE_NAME = "Notizie Ai"

USER_AGENT = "DailyAiBot/1.0 (+https://github.com/Luciogit26/daily-ai)"
HTTP_TIMEOUT = 15
MAX_ITEMS_PER_FEED = 8
MAX_NEW_ARTICLES_PER_RUN = 10

# Fonti RSS configurate (priorità: lab -> tech -> indipendenti -> stampa generale)
RSS_FEEDS: list[dict[str, Any]] = [
    # Lab ufficiali (priorità alta)
    {"name": "OpenAI", "url": "https://openai.com/news/rss.xml", "general_news": False, "priority": 1},
    {"name": "DeepMind", "url": "https://deepmind.google/blog/rss.xml", "general_news": False, "priority": 1},
    {"name": "Hugging Face", "url": "https://huggingface.co/blog/feed.xml", "general_news": False, "priority": 1},
    # Testate tecniche (giornalismo verificato)
    {"name": "Ars Technica", "url": "https://arstechnica.com/ai/feed/", "general_news": False, "priority": 2},
    {"name": "The Verge", "url": "https://theverge.com/rss/ai-artificial-intelligence/index.xml", "general_news": False, "priority": 2},
    {"name": "The Decoder", "url": "https://thedecoder.com/feed/", "general_news": False, "priority": 2},
    {"name": "MarkTechPost", "url": "https://www.marktechpost.com/feed/", "general_news": False, "priority": 2},
    # Analisi tecnica indipendente
    {"name": "Simon Willison", "url": "https://simonwillison.net/atom/everything/", "general_news": True, "priority": 2},
    {"name": "Interconnects", "url": "https://www.interconnects.ai/feed", "general_news": False, "priority": 2},
    # Italiane (stampa generale -> richiede match stretto su AI)
    {"name": "Corriere", "url": "https://xml2.corriereobjects.it/rss/homepage.xml", "general_news": True, "priority": 3},
    {"name": "ANSA", "url": "https://www.ansa.it/sito/ansait_rss.xml", "general_news": True, "priority": 3},
    # Internazionali (stampa generale -> richiede match stretto su AI)
    {"name": "BBC World", "url": "https://feeds.bbci.co.uk/news/world/rss.xml", "general_news": True, "priority": 3},
    {"name": "NYT World", "url": "https://rss.nytimes.com/services/xml/rss/nyt/World.xml", "general_news": True, "priority": 3},
    {"name": "The Guardian", "url": "https://www.theguardian.com/world/rss", "general_news": True, "priority": 3},
]

# Repository GitHub monitorati per la colonna destra "Ultime MCP & GitHub Releases"
WATCHED_REPOS: list[dict[str, str]] = [
    {
        "repo": "modelcontextprotocol/servers",
        "type": "MCP",
        "fallback_desc": "Collezione ufficiale dei server MCP di riferimento per filesystem, Git, database e browser.",
    },
    {
        "repo": "github/github-mcp-server",
        "type": "MCP",
        "fallback_desc": "Server MCP ufficiale GitHub per interrogare PR, issue, release, workflow e code search.",
    },
    {
        "repo": "microsoft/playwright-mcp",
        "type": "MCP",
        "fallback_desc": "Server MCP basato su Playwright per automazione browser leggera via accessibility tree.",
    },
    {
        "repo": "upstash/context7",
        "type": "MCP",
        "fallback_desc": "Server MCP che fornisce documentazione aggiornata e versionata delle librerie nei prompt.",
    },
    {
        "repo": "vllm-project/vllm",
        "type": "Release",
        "fallback_desc": "Motore di inferenza ad alto throughput e bassa latenza per LLM in produzione.",
    },
    {
        "repo": "ggml-org/llama.cpp",
        "type": "Release",
        "fallback_desc": "Runtime C/C++ per eseguire modelli linguistici quantizzati in locale su CPU e GPU.",
    },
    {
        "repo": "ollama/ollama",
        "type": "Release",
        "fallback_desc": "Strumento per scaricare ed eseguire modelli open-weights in locale con API compatibile OpenAI.",
    },
]

# Parole chiave per filtrare testate generaliste (Corriere, ANSA, BBC, NYT, Guardian, ecc.)
AI_RELEVANCE_PATTERN = re.compile(
    r"\b("
    r"ai|a\.i\.|intelligenza artificiale|artificial intelligence|llm|large language model|"
    r"openai|chatgpt|gpt-\d|anthropic|claude|deepmind|gemini|llama|mistral|qwen|deepseek|"
    r"hugging\s?face|nvidia|open[- ]weights|machine learning|deep learning|neural network|"
    r"modello ai|modelli ai|ai act|mcp|model context protocol|agenti ai|ai agent|multimodal"
    r")\b",
    re.IGNORECASE,
)

# Blacklist clickbait / opinioni / rumore commerciale
NOISE_PATTERN = re.compile(
    r"\b("
    r"top \d+ ai tools|best ai tools|will replace your job|you won't believe|"
    r"sponsored|partner content|webinar|register now|black friday|promo code|"
    r"horoscope|celebrity|rumor has it|unconfirmed leak|opinion:|editorial:"
    r")\b",
    re.IGNORECASE,
)

VALID_CATEGORIES = {"Modelli", "Framework", "Strumenti", "Ricerca", "Industria"}


def load_env_file() -> None:
    """Carica variabili da .env locale se presente (senza sovrascrivere env esistenti)."""
    env_path = ROOT_DIR / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"[WARN] Impossibile leggere {path.name}: {exc}")
        return default


def save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def http_get(url: str, headers: dict[str, str] | None = None) -> bytes:
    req_headers = {"User-Agent": USER_AGENT, "Accept": "*/*"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers)
    with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
        return resp.read()


def clean_html(text: str) -> str:
    if not text:
        return ""
    text = html.unescape(text)
    text = re.sub(r"<script[^>]*>.*?</script>", " ", text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"<style[^>]*>.*?</style>", " ", text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def parse_date_iso(raw_date: str) -> str:
    if raw_date:
        raw_date = raw_date.strip()
        # Tentativo ISO-8601
        try:
            dt = datetime.fromisoformat(raw_date.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            pass
        # Tentativo RFC 2822 (RSS standard)
        try:
            dt = email.utils.parsedate_to_datetime(raw_date)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        except Exception:
            pass
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def make_stable_id(source_name: str, url: str, title: str) -> str:
    base = (url or title).strip().lower()
    digest = hashlib.sha256(base.encode("utf-8")).hexdigest()[:12]
    slug = re.sub(r"[^a-z0-9]+", "-", source_name.lower()).strip("-")
    return f"{slug}-{digest}"


def parse_feed(xml_bytes: bytes, source_name: str) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return items

    # RSS 2.0 (<rss><channel><item>)
    channel_items = root.findall(".//item")
    if channel_items:
        for item in channel_items[:MAX_ITEMS_PER_FEED]:
            title = clean_html(item.findtext("title") or "")
            link = (item.findtext("link") or "").strip()
            desc = clean_html(
                item.findtext("description")
                or item.findtext("{http://purl.org/rss/1.0/modules/content/}encoded")
                or ""
            )
            pub_date = (
                item.findtext("pubDate")
                or item.findtext("{http://purl.org/dc/elements/1.1/}date")
                or ""
            )
            if title and link:
                items.append(
                    {
                        "source_name": source_name,
                        "title": title,
                        "url": link,
                        "raw_summary": desc[:900],
                        "published_at": parse_date_iso(pub_date),
                    }
                )
        return items

    # Atom (<feed><entry>)
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    entries = root.findall("atom:entry", ns) or root.findall(".//entry")
    for entry in entries[:MAX_ITEMS_PER_FEED]:
        title = clean_html(entry.findtext("atom:title", namespaces=ns) or entry.findtext("title") or "")
        link = ""
        for link_el in entry.findall("atom:link", ns) + entry.findall("link"):
            rel = link_el.attrib.get("rel", "alternate")
            href = link_el.attrib.get("href", "").strip()
            if href and rel in ("alternate", ""):
                link = href
                break
        desc = clean_html(
            entry.findtext("atom:summary", namespaces=ns)
            or entry.findtext("atom:content", namespaces=ns)
            or entry.findtext("summary")
            or entry.findtext("content")
            or ""
        )
        pub_date = (
            entry.findtext("atom:published", namespaces=ns)
            or entry.findtext("atom:updated", namespaces=ns)
            or entry.findtext("published")
            or entry.findtext("updated")
            or ""
        )
        if title and link:
            items.append(
                {
                    "source_name": source_name,
                    "title": title,
                    "url": link,
                    "raw_summary": desc[:900],
                    "published_at": parse_date_iso(pub_date),
                }
            )
    return items


def prefilter_candidate(item: dict[str, str], general_news: bool) -> bool:
    combined = f"{item['title']} {item['raw_summary']}"
    if NOISE_PATTERN.search(combined):
        return False
    if general_news and not AI_RELEVANCE_PATTERN.search(combined):
        return False
    return True


def infer_category_heuristic(text: str) -> str:
    low = text.lower()
    if any(k in low for k in ("paper", "arxiv", "benchmark", "scaling", "ricerca", "study", "dataset")):
        return "Ricerca"
    if any(k in low for k in ("framework", "library", "sdk", "pytorch", "transformers", "langchain", "runtime")):
        return "Framework"
    if any(k in low for k in ("mcp", "cli", "ide", "tool", "api", "plugin", "webgpu", "browser")):
        return "Strumenti"
    if any(k in low for k in ("model", "weights", "gpt", "gemini", "claude", "llama", "qwen", "deepseek", "multimodal")):
        return "Modelli"
    return "Industria"


def call_gemini_editorial(candidates: list[dict[str, str]], api_key: str) -> list[dict[str, Any]] | None:
    """
    Usa Gemini API (Modalità B) per applicare il filtro anti-rumore rigoroso
    e redigere titolo, sintesi e technical_takeaway in italiano tecnico.
    """
    if not api_key or not candidates:
        return None

    env_model = os.environ.get("GEMINI_MODEL", "").strip()
    models_to_try = (
        [env_model]
        if env_model
        else ["gemini-flash-lite-latest", "gemini-flash-latest", "gemini-3.8-flash", "gemini-3.5-flash-lite"]
    )

    compact_input = [
        {
            "id": c["id"],
            "source_name": c["source_name"],
            "published_at": c["published_at"],
            "title": c["title"],
            "raw_summary": c["raw_summary"][:500],
            "source_url": c["url"],
        }
        for c in candidates
    ]

    prompt = (
        "Sei il caporedattore tecnico della testata italiana 'Notizie Ai'.\n"
        "Valuta i seguenti articoli candidati e applica un FILTRO ANTI-RUMORE RIGOROSO:\n"
        "- SCARTA opinioni personali, clickbait, rumor non confermati, comunicati stampa commerciali senza sostanza tecnica, wrapper banali.\n"
        "- ACCETTA solo rilasci ufficiali di modelli/pesi aperti, framework/strumenti verificabili, paper con risultati empirici, o notizie di industria/normativa AI di reale impatto.\n"
        f"- Seleziona al massimo {MAX_NEW_ARTICLES_PER_RUN} notizie migliori, bilanciando le fonti (lab ufficiali, testate tecniche, analisi indipendenti, stampa internazionale).\n"
        "Per ogni notizia accettata restituisci un oggetto JSON con questi campi esatti:\n"
        '- "id": lo stesso id ricevuto in input\n'
        '- "title": titolo chiaro, fattuale, tradotto e scritto OBBLIGATORIAMENTE in italiano tecnico (max 90 caratteri, MAI lasciare in inglese)\n'
        '- "category": una sola tra "Modelli", "Framework", "Strumenti", "Ricerca", "Industria"\n'
        '- "summary": sintesi tecnica OBBLIGATORIAMENTE in italiano (2-3 frasi, concreta, zero enfasi pubblicitaria)\n'
        '- "technical_takeaway": impatto pratico per sviluppatori o ricercatori in 1 frase OBBLIGATORIAMENTE in italiano\n'
        "Restituisci ESCLUSIVAMENTE un array JSON valido (anche [] se nessuno passa il filtro).\n\n"
        f"CANDIDATI:\n{json.dumps(compact_input, ensure_ascii=False)}"
    )

    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.2,
            "responseMimeType": "application/json",
        },
    }

    last_err: Exception | None = None
    body: dict[str, Any] | None = None
    for attempt in range(2):
        for model in models_to_try:
            endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={urllib.parse.quote(api_key)}"
            req = urllib.request.Request(
                endpoint,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json", "User-Agent": USER_AGENT},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=45) as resp:
                    body = json.loads(resp.read().decode("utf-8"))
                print(f"[AI] Redazione Gemini completata con modello: {model}")
                break
            except Exception as exc:
                last_err = exc
                print(f"[WARN] Modello {model} fallito ({exc}), provo successivo...")
        if body is not None:
            break
        if attempt == 0:
            time.sleep(4)

    if body is None:
        print(f"[WARN] Gemini API non disponibile ({last_err}); salto pubblicazione per evitare articoli non tradotti.")
        return None

    try:
        text = body["candidates"][0]["content"]["parts"][0]["text"].strip()
        # Rimuove eventuali fence markdown
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.DOTALL)
        parsed = json.loads(text)
        if not isinstance(parsed, list):
            return None

        by_id = {c["id"]: c for c in candidates}
        results: list[dict[str, Any]] = []
        for entry in parsed:
            cid = entry.get("id")
            if cid not in by_id:
                continue
            orig = by_id[cid]
            cat = entry.get("category", "Industria")
            if cat not in VALID_CATEGORIES:
                cat = infer_category_heuristic(orig["title"])
            results.append(
                {
                    "id": cid,
                    "published_at": orig["published_at"],
                    "title": str(entry.get("title") or orig["title"])[:90].strip(),
                    "category": cat,
                    "summary": str(entry.get("summary") or orig["raw_summary"])[:520].strip(),
                    "technical_takeaway": str(
                        entry.get("technical_takeaway")
                        or "Aggiornamento tecnico rilevante da monitorare nella propria stack AI."
                    )[:260].strip(),
                    "source_name": orig["source_name"],
                    "source_url": orig["url"],
                }
            )
        return results
    except Exception as exc:
        print(f"[WARN] Errore parsing risposta Gemini ({exc}); attivo fallback euristico.")
        return None


def build_heuristic_articles(candidates: list[dict[str, str]]) -> list[dict[str, Any]]:
    """Fallback locale/cloud se GEMINI_API_KEY non è configurata."""
    results: list[dict[str, Any]] = []
    # In fallback privilegia lab ufficiali e testate tecniche (priority <= 2)
    prioritized = sorted(candidates, key=lambda c: (c["priority"], c["published_at"]), reverse=False)
    for item in prioritized[:MAX_NEW_ARTICLES_PER_RUN]:
        summary = item["raw_summary"] or item["title"]
        if len(summary) > 280:
            summary = summary[:277].rsplit(" ", 1)[0] + "..."
        cat = infer_category_heuristic(f"{item['title']} {summary}")
        results.append(
            {
                "id": item["id"],
                "published_at": item["published_at"],
                "title": item["title"][:90].strip(),
                "category": cat,
                "summary": summary,
                "technical_takeaway": f"Fonte verificata ({item['source_name']}): verifica dettagli e documentazione nel link originale.",
                "source_name": item["source_name"],
                "source_url": item["url"],
            }
        )
    return results


def update_articles() -> int:
    existing_articles: list[dict[str, Any]] = load_json(ARTICLES_PATH, [])
    seen_ids: list[str] = load_json(SEEN_IDS_PATH, [])
    seen_set = set(seen_ids) | {a.get("id") for a in existing_articles if a.get("id")}
    seen_urls = {a.get("source_url") for a in existing_articles if a.get("source_url")}

    candidates: list[dict[str, Any]] = []
    for feed in RSS_FEEDS:
        try:
            xml_bytes = http_get(feed["url"])
            parsed_items = parse_feed(xml_bytes, feed["name"])
            kept = 0
            for item in parsed_items:
                cid = make_stable_id(feed["name"], item["url"], item["title"])
                if cid in seen_set or item["url"] in seen_urls:
                    continue
                if not prefilter_candidate(item, feed["general_news"]):
                    continue
                item["id"] = cid
                item["priority"] = feed["priority"]
                candidates.append(item)
                seen_set.add(cid)
                kept += 1
            print(f"[RSS] {feed['name']}: {len(parsed_items)} letti, {kept} candidati nuovi")
        except Exception as exc:
            print(f"[WARN] Feed {feed['name']} non raggiungibile: {exc}")

    if not candidates:
        print("[INFO] Nessun nuovo candidato trovato.")
        return 0

    # Ordina i candidati per priorità fonte e data più recente, limita batch inviato all'LLM
    candidates.sort(key=lambda c: (c["priority"], -datetime.fromisoformat(c["published_at"].replace("Z", "+00:00")).timestamp()))
    batch = candidates[:20]

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        print("[WARN] GEMINI_API_KEY non configurata: salto pubblicazione per garantire articoli solo in italiano.")
        return 0

    new_articles = call_gemini_editorial(batch, api_key)
    if new_articles is None:
        print("[INFO] Ciclo saltato senza segnare gli ID come letti: verrà ritentato al prossimo aggiornamento.")
        return 0

    if not new_articles:
        print("[INFO] Nessun candidato ha superato il filtro editoriale.")
        # Segna comunque gli ID valutati per non riprocessarli inutilmente
        for c in batch:
            if c["id"] not in seen_ids:
                seen_ids.append(c["id"])
        save_json(SEEN_IDS_PATH, seen_ids)
        return 0

    # Inserisce i nuovi articoli in testa SENZA cancellare lo storico precedente
    new_articles.sort(key=lambda a: a["published_at"], reverse=True)
    updated_articles = new_articles + existing_articles
    save_json(ARTICLES_PATH, updated_articles)

    for c in batch:
        if c["id"] not in seen_ids:
            seen_ids.append(c["id"])
    save_json(SEEN_IDS_PATH, seen_ids)

    print(f"[OK] Aggiunti {len(new_articles)} nuovi articoli a data/articles.json.")
    return len(new_articles)


def update_github_releases() -> int:
    """Aggiorna data/releases.json interrogando le API GitHub per i repo MCP e AI monitorati."""
    gh_token = os.environ.get("GITHUB_TOKEN", "").strip()
    headers = {"Accept": "application/vnd.github+json"}
    if gh_token:
        headers["Authorization"] = f"Bearer {gh_token}"

    existing: list[dict[str, Any]] = load_json(RELEASES_PATH, [])
    existing_by_name = {item.get("name"): item for item in existing}
    refreshed: list[dict[str, Any]] = []
    updated_count = 0

    for entry in WATCHED_REPOS:
        repo = entry["repo"]
        rtype = entry["type"]
        fallback_desc = entry["fallback_desc"]
        prev = existing_by_name.get(repo)

        try:
            # 1) Prova latest release
            rel_data = None
            try:
                raw_rel = http_get(f"https://api.github.com/repos/{repo}/releases/latest", headers=headers)
                rel_data = json.loads(raw_rel.decode("utf-8"))
            except urllib.error.HTTPError:
                rel_data = None

            if rel_data and rel_data.get("tag_name"):
                tag = str(rel_data["tag_name"])[:24]
                url = rel_data.get("html_url") or f"https://github.com/{repo}/releases"
                updated_at = parse_date_iso(rel_data.get("published_at") or "")
                desc = prev.get("description") if prev else fallback_desc
                item = {
                    "id": make_stable_id("gh", repo, repo),
                    "name": repo,
                    "type": rtype,
                    "tag": tag,
                    "description": desc,
                    "url": url,
                    "updated_at": updated_at,
                }
                if not prev or prev.get("tag") != tag:
                    updated_count += 1
                refreshed.append(item)
            else:
                # 2) Fallback: metadati del repository (utile per repo MCP senza GitHub Release formale)
                raw_repo = http_get(f"https://api.github.com/repos/{repo}", headers=headers)
                repo_data = json.loads(raw_repo.decode("utf-8"))
                updated_at = parse_date_iso(repo_data.get("pushed_at") or "")
                desc = prev.get("description") if prev else (repo_data.get("description") or fallback_desc)
                refreshed.append(
                    {
                        "id": make_stable_id("gh", repo, repo),
                        "name": repo,
                        "type": rtype,
                        "tag": prev.get("tag", "active") if prev else "active",
                        "description": desc[:180],
                        "url": repo_data.get("html_url") or f"https://github.com/{repo}",
                        "updated_at": updated_at,
                    }
                )
        except Exception as exc:
            print(f"[WARN] GitHub API {repo}: {exc}")
            if prev:
                refreshed.append(prev)

    if refreshed:
        refreshed.sort(key=lambda r: r.get("updated_at", ""), reverse=True)
        save_json(RELEASES_PATH, refreshed)
        print(f"[OK] Aggiornati {len(refreshed)} elementi in data/releases.json ({updated_count} nuovi tag).")
    return updated_count


def xml_escape(text: str) -> str:
    return (
        str(text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )


def iso_to_rfc2822(iso_str: str) -> str:
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return email.utils.format_datetime(dt.astimezone(timezone.utc))
    except Exception:
        return email.utils.format_datetime(datetime.now(timezone.utc))


def sync_seo_artifacts(now_iso: str) -> None:
    """
    Aggiorna sitemap.xml, feed.xml e inietta in index.html:
    - Dati strutturati Schema.org JSON-LD (WebSite, Organization, CollectionPage, ItemList)
    - HTML pre-renderizzato degli articoli per indicizzazione immediata da parte di Googlebot
    """
    articles: list[dict[str, Any]] = load_json(ARTICLES_PATH, [])
    articles = sorted(
        [a for a in articles if a and a.get("title") and a.get("published_at")],
        key=lambda a: a.get("published_at", ""),
        reverse=True,
    )

    # 1. sitemap.xml
    lastmod = now_iso[:10]
    sitemap_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        "  <url>\n"
        f"    <loc>{SITE_URL}/</loc>\n"
        f"    <lastmod>{lastmod}</lastmod>\n"
        "    <changefreq>hourly</changefreq>\n"
        "    <priority>1.0</priority>\n"
        "  </url>\n"
        "  <url>\n"
        f"    <loc>{SITE_URL}/chi-siamo</loc>\n"
        f"    <lastmod>{lastmod}</lastmod>\n"
        "    <changefreq>monthly</changefreq>\n"
        "    <priority>0.5</priority>\n"
        "  </url>\n"
        "  <url>\n"
        f"    <loc>{SITE_URL}/contatti</loc>\n"
        f"    <lastmod>{lastmod}</lastmod>\n"
        "    <changefreq>monthly</changefreq>\n"
        "    <priority>0.5</priority>\n"
        "  </url>\n"
        "  <url>\n"
        f"    <loc>{SITE_URL}/privacy</loc>\n"
        f"    <lastmod>{lastmod}</lastmod>\n"
        "    <changefreq>monthly</changefreq>\n"
        "    <priority>0.4</priority>\n"
        "  </url>\n"
        "  <url>\n"
        f"    <loc>{SITE_URL}/cookie</loc>\n"
        f"    <lastmod>{lastmod}</lastmod>\n"
        "    <changefreq>monthly</changefreq>\n"
        "    <priority>0.4</priority>\n"
        "  </url>\n"
        "  <url>\n"
        f"    <loc>{SITE_URL}/feed.xml</loc>\n"
        f"    <lastmod>{lastmod}</lastmod>\n"
        "    <changefreq>hourly</changefreq>\n"
        "    <priority>0.6</priority>\n"
        "  </url>\n"
        "</urlset>\n"
    )
    SITEMAP_PATH.write_text(sitemap_xml, encoding="utf-8")

    # 2. feed.xml (RSS 2.0)
    rss_items: list[str] = []
    for item in articles[:20]:
        desc = f"{item.get('summary', '')} Impatto tecnico: {item.get('technical_takeaway', '')}".strip()
        rss_items.append(
            "    <item>\n"
            f"      <title>{xml_escape(item.get('title', ''))}</title>\n"
            f"      <link>{xml_escape(item.get('source_url', SITE_URL))}</link>\n"
            f"      <guid isPermaLink=\"false\">{xml_escape(item.get('id', ''))}</guid>\n"
            f"      <pubDate>{iso_to_rfc2822(item.get('published_at', now_iso))}</pubDate>\n"
            f"      <category>{xml_escape(item.get('category', 'AI'))}</category>\n"
            f"      <description>{xml_escape(desc)}</description>\n"
            "    </item>"
        )
    feed_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">\n'
        "  <channel>\n"
        f"    <title>{SITE_NAME} — Notizie aggiornate sulla Ai</title>\n"
        f"    <link>{SITE_URL}/</link>\n"
        "    <description>Rassegna tecnica italiana su modelli, framework, server MCP, GitHub Releases e ricerca AI.</description>\n"
        "    <language>it-IT</language>\n"
        f"    <lastBuildDate>{iso_to_rfc2822(now_iso)}</lastBuildDate>\n"
        f'    <atom:link href="{SITE_URL}/feed.xml" rel="self" type="application/rss+xml" />\n'
        + "\n".join(rss_items)
        + "\n  </channel>\n"
        "</rss>\n"
    )
    FEED_PATH.write_text(feed_xml, encoding="utf-8")

    # 3. Aggiornamento JSON-LD e pre-render SSR in index.html
    if not INDEX_PATH.exists():
        return
    index_html = INDEX_PATH.read_text(encoding="utf-8")

    item_list_elements = []
    for idx, item in enumerate(articles[:25], start=1):
        item_list_elements.append(
            {
                "@type": "ListItem",
                "position": idx,
                "item": {
                    "@type": "NewsArticle",
                    "headline": item.get("title", ""),
                    "description": item.get("summary", ""),
                    "datePublished": item.get("published_at", now_iso),
                    "inLanguage": "it-IT",
                    "articleSection": item.get("category", "AI"),
                    "url": item.get("source_url", f"{SITE_URL}/"),
                    "publisher": {
                        "@type": "Organization",
                        "name": item.get("source_name", SITE_NAME),
                    },
                },
            }
        )

    jsonld_obj = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "WebSite",
                "@id": f"{SITE_URL}/#website",
                "url": f"{SITE_URL}/",
                "name": SITE_NAME,
                "description": "Notizie tecniche aggiornate ogni 12 ore su intelligenza artificiale, modelli, framework, server MCP e ricerca.",
                "inLanguage": "it-IT",
            },
            {
                "@type": "Organization",
                "@id": f"{SITE_URL}/#organization",
                "name": SITE_NAME,
                "url": f"{SITE_URL}/",
                "logo": {
                    "@type": "ImageObject",
                    "url": f"{SITE_URL}/assets/og-cover.png",
                    "width": 1200,
                    "height": 630,
                },
            },
            {
                "@type": "CollectionPage",
                "@id": f"{SITE_URL}/#webpage",
                "url": f"{SITE_URL}/",
                "name": "Notizie AI oggi — Modelli, Framework, MCP e Ricerca",
                "isPartOf": {"@id": f"{SITE_URL}/#website"},
                "dateModified": now_iso,
                "inLanguage": "it-IT",
                "mainEntity": {
                    "@type": "ItemList",
                    "numberOfItems": len(item_list_elements),
                    "itemListElement": item_list_elements,
                },
            },
        ],
    }

    jsonld_block = (
        "<!-- SEO_JSONLD_START -->\n"
        '  <script type="application/ld+json">\n'
        + json.dumps(jsonld_obj, ensure_ascii=False, indent=2)
        + "\n  </script>\n"
        "  <!-- SEO_JSONLD_END -->"
    )
    index_html = re.sub(
        r"<!-- SEO_JSONLD_START -->.*?<!-- SEO_JSONLD_END -->",
        lambda _: jsonld_block,
        index_html,
        flags=re.DOTALL,
    )

    ssr_cards: list[str] = []
    for item in articles[:15]:
        title = html.escape(item.get("title", ""))
        summary = html.escape(item.get("summary", ""))
        takeaway = html.escape(item.get("technical_takeaway", ""))
        cat = html.escape(item.get("category", "AI"))
        src_name = html.escape(item.get("source_name", ""))
        src_url = html.escape(item.get("source_url", f"{SITE_URL}/"))
        pub = html.escape(item.get("published_at", "")[:10])
        ssr_cards.append(
            f'            <article class="archive-card">\n'
            f'              <div class="archive-card-top"><span class="category-badge" data-cat="{cat}">{cat}</span><time class="article-date">{pub}</time></div>\n'
            f'              <h3 class="archive-title"><a href="{src_url}" target="_blank" rel="noopener noreferrer">{title}</a></h3>\n'
            f'              <p class="archive-summary">{summary}</p>\n'
            f'              <div class="takeaway-box"><span class="takeaway-label">Impatto Tecnico</span>{takeaway}</div>\n'
            f'              <div class="card-footer"><span class="source-meta"><span class="source-name">{src_name}</span></span><a class="read-link" href="{src_url}" target="_blank" rel="noopener noreferrer">Fonte →</a></div>\n'
            f"            </article>"
        )

    ssr_block = (
        "<!-- SEO_SSR_START -->\n"
        + "\n".join(ssr_cards)
        + "\n            <!-- SEO_SSR_END -->"
    )
    index_html = re.sub(
        r"<!-- SEO_SSR_START -->.*?<!-- SEO_SSR_END -->",
        lambda _: ssr_block,
        index_html,
        flags=re.DOTALL,
    )
    INDEX_PATH.write_text(index_html, encoding="utf-8")
    print(f"[SEO] Aggiornati sitemap.xml, feed.xml e pre-render JSON-LD/HTML ({len(articles[:15])} articoli).")


def main() -> int:
    load_env_file()
    print("=== Daily Ai: avvio ciclo di aggiornamento ===")
    new_articles = update_articles()
    new_releases = update_github_releases()
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    save_json(META_PATH, {"last_updated": now_iso})
    sync_seo_artifacts(now_iso)
    print(f"=== Completato: +{new_articles} articoli, +{new_releases} nuove release ===")
    return 0


if __name__ == "__main__":
    sys.exit(main())
