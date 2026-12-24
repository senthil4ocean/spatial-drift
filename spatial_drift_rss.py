#!/usr/bin/env python3
# ==============================================================================
#  SPATIAL DRIFT — Weekly RSS Harvester (no AI, no API key, no per-token cost)
# ==============================================================================
#
#  Harvests real Earth-science, remote sensing, GIS, hazard, mining, space,
#  and India geospatial articles directly from publisher RSS/Atom feeds.
#
#  Schedule: Weekly — every Monday at 01:53 UTC (07:23 AM IST).
#
#  Changes in v2.1 (Dec 2026 audit):
#    - Switched cadence to weekly (RECENCY_DAYS=8 for 1-day cron safety buffer).
#    - Removed 3 feeds that returned 0 articles across all 7 editions
#      (Mining Weekly, PIB India, broken Down To Earth /rss/all) and NRCan
#      Geospatial (1 article in 7 editions, now empty XML).
#    - Replaced with verified active feeds (Mining Technology, International
#      Mining, Northern Miner, BGS, ScienceDaily Geology, Down To Earth S3,
#      Mongabay India, The Hindu Environment, Livemint Science, ISRO/NRSC
#      Google News RSS, Geoawesomeness, GIM International, Geo Week News,
#      GIS Lounge, LIDAR Magazine, OpenStreetMap Blog, GPS World, Copernicus
#      Climate Change, Global EO Agencies Google News RSS, EarthSky).
#    - Moved Mongabay (global) to SHARED so off-topic wildlife items don't leak
#      into Global Geospatial Intelligence.
#    - Added global per-source cap (MAX_PER_SOURCE_GLOBAL=4) alongside
#      MAX_PER_SOURCE=2 per domain for stronger source diversity.
#    - Cleaned WordPress RSS boilerplate ("The post ... appeared first on ...").
#    - Exported published_iso and live feed_health into articles.json so the
#      website Sources modal & Feed Health card stay synced automatically.
#    - Automatically updates docs/sitemap.xml <lastmod>.
#
#  ENV
#  ---
#    TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID   required to send; otherwise printed
#    RECENCY_DAYS            default 8 (weekly + 1 day buffer)
#    MAX_PER_DOMAIN          default 8
#    MAX_PER_SOURCE          default 2 (per domain)
#    MAX_PER_SOURCE_GLOBAL   default 4 (across entire edition)
#    SKIP_TELEGRAM           set to 1 to build JSON only
# ==============================================================================

import os
import re
import sys
import json
import time
import html
import shutil
import concurrent.futures
from pathlib import Path
from email.utils import format_datetime
from xml.sax.saxutils import escape as xml_esc
from datetime import datetime, timezone, timedelta

try:
    import feedparser
except ImportError:
    sys.exit("Missing dependency: pip install feedparser")
try:
    import requests
except ImportError:
    sys.exit("Missing dependency: pip install requests")

# ------------------------------------------------------------------ settings --
IST = timezone(timedelta(hours=5, minutes=30))
RECENCY_DAYS          = int(os.environ.get("RECENCY_DAYS", "8"))
MAX_PER_DOMAIN        = int(os.environ.get("MAX_PER_DOMAIN", "12"))
MAX_PER_SOURCE        = int(os.environ.get("MAX_PER_SOURCE", "2"))
MAX_PER_SOURCE_GLOBAL = int(os.environ.get("MAX_PER_SOURCE_GLOBAL", "4"))
MAX_PER_GNEWS_DOMAIN  = int(os.environ.get("MAX_PER_GNEWS_DOMAIN", "8"))
SKIP_TELEGRAM         = os.environ.get("SKIP_TELEGRAM", "") == "1"
TELEGRAM_BOT_TOKEN      = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID        = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
TELEGRAM_TOP_PER_DOMAIN = int(os.environ.get("TELEGRAM_TOP_PER_DOMAIN", "2"))
TELEGRAM_MSG_LIMIT      = 4096
TELEGRAM_SAFE_LIMIT     = 3900
FETCH_TIMEOUT         = 18
FETCH_WORKERS         = 8
SITE_URL              = "https://senthil4ocean.github.io/spatial-drift/"
UA = "Mozilla/5.0 (compatible; SpatialDriftBot/2.1; +https://github.com/senthil4ocean/spatial-drift)"

ROOT             = Path(__file__).resolve().parent
DATA_DIR         = ROOT / "data"
DOCS_DIR         = ROOT / "docs"
ARCHIVE_DIR      = DATA_DIR / "archive"
DOCS_ARCHIVE_DIR = DOCS_DIR / "archive"

# --------------------------------------------------------------------- feeds --
# Feeds whose entire output belongs to one domain (verified Dec 2026 unless noted).
DEDICATED = {
    "Remote Sensing & GIS": [
        ("Geoawesomeness", "https://geoawesomeness.com/feed/"),                                          # verified 2026-12-24
        ("GIM International", "https://www.gim-international.com/rss"),                                  # verified 2026-12-24
        ("Geo Week News", "https://www.geoweeknews.com/feed"),                                           # verified 2026-12-24
        ("GIS Lounge", "https://www.gislounge.com/feed/"),                                               # verified 2026-12-24
        ("LIDAR Magazine", "https://lidarmag.com/feed/"),                                                # verified 2026-12-24
        ("OpenStreetMap Blog", "https://blog.openstreetmap.org/feed/"),                                  # verified 2026-12-24
        ("Geospatial World", "https://www.geospatialworld.net/feed/"),                                   # verified 2026-12-24
        ("NASA Science Earth", "https://science.nasa.gov/feed/?science_org=19791%2C22453"),              # active in archives
        ("ESA Observing the Earth", "https://www.esa.int/rssfeed/Our_Activities/Observing_the_Earth"),   # watch: 404 on 2026-12-24
    ],
    "Climatology & Atmospheric Science": [
        ("Nature Climate Change", "https://www.nature.com/nclimate.rss"),                                # verified (RSS 1.0)
        ("Carbon Brief", "https://www.carbonbrief.org/feed/"),                                           # verified 2026-12-24
        ("Copernicus Climate Change", "https://climate.copernicus.eu/rss.xml"),                          # verified 2026-12-24
    ],
    "Oceanography & Marine Science": [
        ("NOAA Ocean Service", "https://oceanservice.noaa.gov/rss/nosnews.xml"),                         # active in archives
        ("Woods Hole (WHOI)", "https://www.whoi.edu/feed/"),                                             # active in archives
        ("ScienceDaily Oceanography", "https://www.sciencedaily.com/rss/earth_climate/oceanography.xml"),  # verified 2026-12-24
        ("Oceanography (Google News)", "https://news.google.com/rss/search?q=(oceanography+OR+%22sea+level%22+OR+%22deep+sea%22+OR+%22coral+reef%22+OR+AMOC)+when:8d&hl=en-US&gl=US&ceid=US:en"),  # verified 2026-12-24
    ],
    "Plate Tectonics & Seismology": [
        ("USGS Earthquakes M4.5+", "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_week.atom"),  # verified 2026-12-24
        ("USGS Significant Earthquakes", "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/significant_month.atom"),  # verified 2026-12-24
        ("ScienceDaily Earthquakes", "https://www.sciencedaily.com/rss/earth_climate/earthquakes.xml"),  # verified 2026-12-24
        ("Seismology (Google News)", "https://news.google.com/rss/search?q=(earthquake+OR+seismic+OR+subduction+OR+tectonic+OR+tsunami)+(research+OR+USGS)+when:8d&hl=en-US&gl=US&ceid=US:en"),  # verified 2026-12-24
    ],
    "Volcanology": [
        ("Smithsonian GVP Weekly Volcanic Activity", "https://volcano.si.edu/news/WeeklyVolcanoRSS.xml"),  # verified 2026-12-24
        ("The Watchers", "https://watchers.news/feed/"),                                                 # verified 2026-12-24
        ("ScienceDaily Volcanoes", "https://www.sciencedaily.com/rss/earth_climate/volcanoes.xml"),      # verified 2026-12-24
        ("Volcanology (Google News)", "https://news.google.com/rss/search?q=(volcano+OR+eruption+OR+magma+OR+caldera+OR+lava)+(USGS+OR+monitoring+OR+research+OR+satellite+OR+observatory+OR+ash)+when:8d&hl=en-US&gl=US&ceid=US:en"),  # verified 2026-12-24
    ],
    "Mining & Geology": [
        # Removed: Mining Weekly (0 items in 7 runs), NRCan Geospatial (1 item in 7 runs, empty XML)
        ("MINING.COM", "https://www.mining.com/feed/"),                                                  # verified 2026-12-24
        ("Mining Technology", "https://www.mining-technology.com/feed/"),                                # verified 2026-12-24
        ("International Mining", "https://im-mining.com/feed/"),                                         # verified 2026-12-24
        ("The Northern Miner", "https://www.northernminer.com/feed/"),                                   # verified 2026-12-24
        ("British Geological Survey", "https://www.bgs.ac.uk/feed/"),                                    # verified 2026-12-24
        ("ScienceDaily Geology", "https://www.sciencedaily.com/rss/earth_climate/geology.xml"),          # verified 2026-12-24
    ],
    "Space & Geodesy": [
        ("Spaceflight Now", "https://spaceflightnow.com/feed/"),                                         # verified 2026-12-24
        ("NASA JPL", "https://www.jpl.nasa.gov/feeds/news/"),                                            # verified 2026-12-24
        ("GPS World", "https://www.gpsworld.com/feed/"),                                                 # verified 2026-12-24
        ("Phys.org Space", "https://phys.org/rss-feed/space-news/"),                                     # verified 2026-12-24
        ("ScienceDaily Space", "https://www.sciencedaily.com/rss/space_time.xml"),                       # verified 2026-12-24
        ("SpaceNews", "https://spacenews.com/feed/"),                                                    # active in archives
        ("Space & Geodesy (Google News)", "https://news.google.com/rss/search?q=(geodesy+OR+GNSS+OR+Galileo+OR+BeiDou+OR+NavIC+OR+%22synthetic+aperture+radar%22+OR+Landsat+OR+Sentinel)+when:8d&hl=en-US&gl=US&ceid=US:en"),  # verified 2026-12-24
    ],
    "Cryosphere & Polar Science": [
        ("The Cryosphere (Copernicus)", "https://tc.copernicus.org/xml/rss2_0.xml"),                     # verified 2026-12-24
        ("Eye on the Arctic", "https://www.rcinet.ca/eye-on-the-arctic/feed/"),                          # verified 2026-12-24
        ("ScienceDaily Ice & Polar", "https://www.sciencedaily.com/rss/earth_climate/ice_ages.xml"),     # verified 2026-12-24
        ("Cryosphere & Polar (Google News)", "https://news.google.com/rss/search?q=(%22ice+sheet%22+OR+%22sea+ice%22+OR+permafrost+OR+glacier+OR+Antarctic+OR+Greenland)+(melt+OR+study+OR+climate+OR+satellite+OR+research+OR+NASA+OR+ESA)+when:8d&hl=en-US&gl=US&ceid=US:en"),  # verified 2026-12-24
    ],
    "Disaster & Hazard Monitoring": [
        ("GDACS", "https://www.gdacs.org/xml/rss.xml"),                                                  # verified 2026-12-24
        ("Copernicus Emergency Management Service", "https://mapping.emergency.copernicus.eu/latest/feed/"),  # verified 2026-12-24
        ("ReliefWeb", "https://reliefweb.int/updates/rss.xml"),                                          # active in archives
        ("ScienceDaily Natural Disasters", "https://www.sciencedaily.com/rss/earth_climate/natural_disasters.xml"),  # verified 2026-12-24
        ("Disaster Monitoring (Google News)", "https://news.google.com/rss/search?q=(flood+OR+landslide+OR+cyclone+OR+hurricane+OR+typhoon+OR+wildfire)+(satellite+OR+mapping+OR+%22early+warning%22+OR+evacuation+OR+emergency)+when:8d&hl=en-US&gl=US&ceid=US:en"),  # verified 2026-12-24
    ],
    "India": [
        # Removed: PIB India (0 items in 7 runs, HTTP 403), old Down To Earth /rss/all (0 items, HTTP 404),
        # and generic gadget-heavy Indian Express Technology / The Hindu Sci-Tech (replaced with Science & Environment feeds).
        ("The Hindu Science", "https://www.thehindu.com/sci-tech/science/feeder/default.rss"),                  # verified 2026-12-24
        ("The Hindu Environment", "https://www.thehindu.com/sci-tech/energy-and-environment/feeder/default.rss"),  # verified 2026-12-24
        ("Down To Earth", "https://prod-qt-images.s3.amazonaws.com/production/downtoearth/feed.xml"),            # verified 2026-12-24
        ("Mongabay India", "https://india.mongabay.com/feed/"),                                                  # verified 2026-12-24
        ("Livemint Science", "https://www.livemint.com/rss/science"),                                            # verified 2026-12-24
        ("ISRO & NRSC (Google News)", "https://news.google.com/rss/search?q=(ISRO+OR+NRSC+OR+Bhuvan+OR+NavIC+OR+SVAMITVA)+India+when:8d&hl=en-IN&gl=IN&ceid=IN:en"),  # verified 2026-12-24
        ("India Geospatial (Google News)", "https://news.google.com/rss/search?q=India+(geospatial+OR+GIS+OR+%22remote+sensing%22+OR+%22earth+observation%22+OR+landslide+OR+cyclone)+when:8d&hl=en-IN&gl=IN&ceid=IN:en"),  # verified 2026-12-24
    ],
    "Global Geospatial Intelligence": [
        # Moved Mongabay global to SHARED so non-geospatial wildlife stories require keyword match.
        ("Global EO Agencies (Google News)", "https://news.google.com/rss/search?q=(ESA+OR+NASA+OR+JAXA+OR+CNSA+OR+INPE+OR+CSIRO+OR+Copernicus)+(%22earth+observation%22+OR+satellite+OR+geospatial+OR+mapping)+when:8d&hl=en-US&gl=US&ceid=US:en"),  # verified 2026-12-24
        ("Global Satellite Mapping (Google News)", "https://news.google.com/rss/search?q=(%22earth+observation%22+OR+%22geospatial+intelligence%22+OR+%22satellite+mapping%22+OR+%22digital+twin%22+Earth)+when:8d&hl=en-US&gl=US&ceid=US:en"),  # verified 2026-12-24
    ],
}

# General science feeds, routed to a domain by keyword match.
SHARED = [
    ("Phys.org Earth", "https://phys.org/rss-feed/earth-news/"),                                         # verified 2026-12-24
    ("ScienceDaily Earth & Climate", "https://www.sciencedaily.com/rss/earth_climate.xml"),              # verified 2026-12-24
    ("Nature", "https://www.nature.com/nature.rss"),                                                     # verified (RSS 1.0)
    ("Nature Geoscience", "https://www.nature.com/ngeo.rss"),                                            # verified (RSS 1.0)
    ("Eos (AGU)", "https://eos.org/feed"),                                                               # verified 2026-12-24
    ("EarthSky", "https://earthsky.org/feed/"),                                                          # verified 2026-12-24
    ("Mongabay", "https://news.mongabay.com/feed/"),                                                     # verified 2026-12-24
]

# Domain display order, emoji, and keywords used to route SHARED items.
DOMAINS = [
    ("🛰️", "Remote Sensing & GIS",
     "satellite imagery|earth observation|remote sensing|lidar|synthetic aperture|\\bsar\\b|hyperspectral|"
     "sentinel-|landsat|planet labs|maxar|insar|interferometr|change detection|\\bgis\\b|geospatial|"
     "digital twin|arcgis|qgis|openstreetmap|geocod|cartograph|mapping technolog"),
    ("🌡️", "Climatology & Atmospheric Science",
     "climate change|global warming|atmospher|\\bipcc\\b|methane|carbon dioxide|\\bco2\\b|heatwave|heat wave|"
     "el ni[nñ]o|la ni[nñ]a|\\benso\\b|jet stream|climate model|aerosol|ozone|monsoon|greenhouse gas|"
     "carbon budget|emission|drought index|precipitation extreme"),
    ("🌊", "Oceanography & Marine Science",
     "ocean|marine|sea level|coral|\\bamoc\\b|salinity|acidification|deep.?sea|estuar|tide|"
     "altimetry|argo float|fisher|seagrass|mangrove|plankton|reef"),
    ("🏔️", "Plate Tectonics & Seismology",
     "earthquake|seismic|seismolog|tectonic|fault|subduction|mantle|rupture|aftershock|tsunami|"
     "crustal deformation|magnitude [0-9]|\\bgnss\\b"),
    ("🌋", "Volcanology",
     "volcan|eruption|lava|magma|ash plume|pyroclastic|caldera|fumarole|\\bvei\\b"),
    ("⛏️", "Mining & Geology",
     "mining|\\bmine\\b|mineral|lithium|cobalt|rare earth|copper|nickel|uranium|ore body|"
     "geolog|stratigraph|sediment|mineralog|geochronolog|tailings|quarry|geomorpholog|soil erosion"),
    ("🚀", "Space & Geodesy",
     "satellite launch|launch|rocket|spacecraft|orbit|constellation|\\bgps\\b|galileo|beidou|navic|"
     "geodesy|reference frame|\\bitrf\\b|\\bgrace\\b|lunar|mars mission|space agency|space station"),
    ("🧊", "Cryosphere & Polar Science",
     "arctic|antarctic|ice sheet|ice shelf|permafrost|glacier|sea ice|polar|ice core|cryospher|"
     "greenland|thwaites|snow cover|frozen ground"),
    ("🆘", "Disaster & Hazard Monitoring",
     "flood|landslide|mudslide|cyclone|hurricane|typhoon|storm surge|wildfire|forest fire|drought|"
     "disaster|evacuat|casualt|displaced|humanitarian|early warning|dam failure|"
     "radiation leak|nuclear accident|chemical spill|avalanche|emergency"),
    ("🇮🇳", "India",
     "india|indian|\\bisro\\b|\\bnrsc\\b|survey of india|svamitva|gati shakti|bhuvan|navic|"
     "chennai|bengaluru|mumbai|delhi|kerala|tamil nadu|andhra|odisha|gujarat|bay of bengal"),
    ("🌐", "Global Geospatial Intelligence",
     "china|chinese|russia|russian|roscosmos|\\bcnsa\\b|beidou|gaofen|japan|\\bjaxa\\b|korea|kompsat|"
     "brazil|\\binpe\\b|argentina|conae|australia|csiro|new zealand|\\blinz\\b|pacific island|caribbean"),
]

# Routing priority for SHARED items: specific events & regions first, then
# Remote Sensing & GIS before broader science catch-alls.
ROUTE_ORDER = [
    "Disaster & Hazard Monitoring",
    "Volcanology",
    "Plate Tectonics & Seismology",
    "India",
    "Global Geospatial Intelligence",
    "Remote Sensing & GIS",
    "Cryosphere & Polar Science",
    "Oceanography & Marine Science",
    "Climatology & Atmospheric Science",
    "Space & Geodesy",
    "Mining & Geology",
]

GLOBAL_GEO_TERMS = (
    "satellit|remote sensing|earth observation|geospatial|mapping|cartograph|"
    "\\bgis\\b|geodes|survey|imagery|\\bsar\\b|lidar|land cover|deforestation"
)

# Optional relevance filter regex for feeds that occasionally include off-topic
# lifestyle/promotional items.
SOURCE_FILTER = {
    "The Hindu Science": re.compile(
        r"earth|climate|ocean|marine|weather|monsoon|space|isro|satellite|asteroid|planet|"
        r"earthquake|volcan|glacier|geolog|mineral|forest|biodivers|flood|drought|cyclone|"
        r"emission|carbon|environment|soil|river|coastal|mapping|gis|lidar|radar|science",
        re.IGNORECASE,
    ),
    "Livemint Science": re.compile(
        r"earth|climate|ocean|space|isro|nasa|satellite|earthquake|volcan|glacier|geolog|"
        r"mineral|monsoon|cyclone|flood|emission|environment|arctic|antarctic|solar",
        re.IGNORECASE,
    ),
}

# Promotional / spam title patterns to skip (e.g., "call for submissions")
SKIP_TITLE_RE = re.compile(
    r"(share your story|looking for authentic content|webinar registration|sponsored post|register now for|santa.?s|glacier bank|trading cards)",
    re.IGNORECASE,
)

# Metaphorical keyword exclusions so science/news puns don't enter physical domains
DOMAIN_EXCLUSIONS = {
    "Plate Tectonics & Seismology": re.compile(
        r"\b(molecular|economic|political|cultural|financial|literary|electoral|social|corporate|protein|enzyme)\s+(earthquake|seismic|tsunami|fault line)s?\b",
        re.IGNORECASE,
    ),
    "Volcanology": re.compile(
        r"\b(political|economic|social)\s+(volcano|eruption)s?\b",
        re.IGNORECASE,
    ),
}

# --------------------------------------------------------------- utilities ----
def now_ist():
    return datetime.now(IST)

def esc_html(t):
    return html.escape(str(t or ""), quote=False)

BOILERPLATE_PATTERNS = [
    re.compile(r"\s*The post\s+.+?\s+appeared first on\s+.+?\.?\s*$", re.IGNORECASE),
    re.compile(r"\s*Read more\s+on\s+.+?\.?\s*$", re.IGNORECASE),
    re.compile(r"\s*Continue reading\s*(\.\.\.|…)?\s*$", re.IGNORECASE),
    re.compile(r"\s*\[(?:\.\.\.|…)\]\s*$"),
    re.compile(r"\s*\[\s*…\s*\]\s*"),
]

def clean_text(t, limit=420):
    if not t:
        return ""
    t = re.sub(r"<[^>]+>", " ", str(t))          # strip HTML markup
    t = html.unescape(t)
    t = re.sub(r"\s+", " ", t).strip()
    for pat in BOILERPLATE_PATTERNS:
        t = pat.sub("", t).strip()
    if len(t) > limit:
        cut = t[:limit].rsplit(" ", 1)[0]
        t = cut + "…"
    return t

def is_valid_url(u):
    return isinstance(u, str) and u.startswith(("http://", "https://")) and len(u) > 12

def norm_title(t):
    return re.sub(r"[^a-z0-9]", "", str(t or "").lower())[:70]

def entry_datetime(e):
    for key in ("published_parsed", "updated_parsed"):
        tm = e.get(key)
        if tm:
            try:
                return datetime(*tm[:6], tzinfo=timezone.utc)
            except Exception:
                pass
    return None

def fetch_feed(url):
    """Fetch with a real UA, then hand the bytes to feedparser."""
    r = requests.get(
        url,
        timeout=FETCH_TIMEOUT,
        headers={
            "User-Agent": UA,
            "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*",
        },
    )
    r.raise_for_status()
    return feedparser.parse(r.content)

def extract_publisher(entry, fallback_source, raw_title):
    """For Google News RSS items, extract real publisher name from <source> and strip trailing suffix."""
    pub_name = fallback_source
    cleaned_title = raw_title
    if "Google News" in fallback_source:
        src_obj = entry.get("source")
        src_title = ""
        if isinstance(src_obj, dict):
            src_title = (src_obj.get("title") or "").strip()
        elif hasattr(src_obj, "get"):
            src_title = (src_obj.get("title") or "").strip()
        if src_title:
            pub_name = src_title
            suffix = f" - {src_title}"
            if cleaned_title.endswith(suffix):
                cleaned_title = cleaned_title[: -len(suffix)].strip()
        elif " - " in cleaned_title:
            parts = cleaned_title.rsplit(" - ", 1)
            if 2 <= len(parts[1]) <= 45:
                cleaned_title, pub_name = parts[0].strip(), parts[1].strip()
    return pub_name, cleaned_title

def build_rss_feed(payload, all_articles_sorted):
    """Generate standards-compliant RSS 2.0 feed (docs/feed.xml)."""
    now_rfc = format_datetime(datetime.now(timezone.utc))
    items_xml = []
    for a in all_articles_sorted[:50]:
        link = a.get("url") or SITE_URL
        title = a.get("title") or ""
        desc = a.get("summary") or ""
        src = a.get("source") or ""
        dom = a.get("_domain") or ""
        meta_line = f"{src} · {dom}" if src and dom else (src or dom)
        full_desc = f"{desc}\n\n{meta_line}".strip() if desc else meta_line
        pub_rfc = now_rfc
        if a.get("published_iso"):
            try:
                pub_rfc = format_datetime(datetime.fromisoformat(a["published_iso"].replace("Z", "+00:00")))
            except Exception:
                pass
        guid_str = link
        items_xml.append(
            "    <item>\n"
            f"      <title>{xml_esc(title)}</title>\n"
            f"      <link>{xml_esc(link)}</link>\n"
            f"      <guid isPermaLink=\"true\">{xml_esc(guid_str)}</guid>\n"
            f"      <pubDate>{pub_rfc}</pubDate>\n"
            f"      <category>{xml_esc(dom)}</category>\n"
            f"      <description>{xml_esc(full_desc)}</description>\n"
            "    </item>"
        )
    rss = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">\n'
        '  <channel>\n'
        '    <title>SpatialDrift — Weekly Geospatial Brief</title>\n'
        f'    <link>{xml_esc(SITE_URL)}</link>\n'
        f'    <atom:link href="{xml_esc(SITE_URL + "feed.xml")}" rel="self" type="application/rss+xml" />\n'
        '    <description>Explore · Analyze · Anticipate. Weekly Earth science, remote sensing, GIS, hazard monitoring, space geodesy, and India geospatial brief.</description>\n'
        '    <language>en</language>\n'
        f'    <lastBuildDate>{now_rfc}</lastBuildDate>\n'
        f'    <image><url>{xml_esc(SITE_URL + "assets/icon-192.png")}</url><title>SpatialDrift</title><link>{xml_esc(SITE_URL)}</link></image>\n'
        + "\n".join(items_xml) + "\n"
        '  </channel>\n'
        '</rss>\n'
    )
    (DOCS_DIR / "feed.xml").write_text(rss, encoding="utf-8")

def build_json_feed(payload, all_articles_sorted):
    """Generate JSON Feed 1.1 (docs/feed.json)."""
    jf = {
        "version": "https://jsonfeed.org/version/1.1",
        "title": "SpatialDrift — Weekly Geospatial Brief",
        "home_page_url": SITE_URL,
        "feed_url": SITE_URL + "feed.json",
        "icon": SITE_URL + "assets/icon-512.png",
        "favicon": SITE_URL + "assets/favicon-64.png",
        "description": "Explore · Analyze · Anticipate. Weekly Earth science and spatial technology brief.",
        "language": "en",
        "items": [
            {
                "id": a.get("url") or f"{SITE_URL}#{norm_title(a.get('title'))}",
                "url": a.get("url") or SITE_URL,
                "title": a.get("title") or "",
                "content_text": a.get("summary") or a.get("title") or "",
                "date_published": a.get("published_iso") or payload.get("generated_at_utc"),
                "tags": [t for t in [a.get("_domain"), a.get("source")] if t],
            }
            for a in all_articles_sorted[:50]
        ],
    }
    (DOCS_DIR / "feed.json").write_text(json.dumps(jf, ensure_ascii=False, indent=2), encoding="utf-8")

def sync_public_archive():
    """Mirror data/archive/*.json to docs/archive/ (stripping private feed_health) and write index.json."""
    DOCS_ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    entries = []
    for src_path in sorted(ARCHIVE_DIR.glob("articles-*.json"), reverse=True):
        try:
            obj = json.loads(src_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        edition_id = src_path.stem.replace("articles-", "")
        public_obj = {k: v for k, v in obj.items() if k != "feed_health"}
        dest = DOCS_ARCHIVE_DIR / src_path.name
        dest.write_text(json.dumps(public_obj, ensure_ascii=False, indent=2), encoding="utf-8")
        # Format clean date label without time
        date_label = edition_id
        try:
            dt = datetime.strptime(edition_id, "%Y-%m-%d")
            date_label = dt.strftime("%d %B %Y")
        except Exception:
            pass
        entries.append({
            "id": edition_id,
            "file": f"archive/{src_path.name}",
            "display_date": date_label,
            "total_articles": (obj.get("stats") or {}).get("total_articles", 0),
        })
    manifest = {
        "updated_date": datetime.now(IST).strftime("%d %B %Y"),
        "editions": entries,
    }
    (DOCS_ARCHIVE_DIR / "index.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return len(entries)

def update_sitemap(iso_date):
    sitemap_path = DOCS_DIR / "sitemap.xml"
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        '  <url>\n'
        f'    <loc>{SITE_URL}</loc>\n'
        f'    <lastmod>{iso_date}</lastmod>\n'
        '    <changefreq>weekly</changefreq>\n'
        '    <priority>1.0</priority>\n'
        '  </url>\n'
        '</urlset>\n'
    )
    sitemap_path.write_text(xml, encoding="utf-8")

# ------------------------------------------------------------------ harvest ---
feed_report = []   # dicts: {source, url, domain, status, in_window}

def harvest(source, url, domain_label="Shared Science Feeds"):
    """Return a list of normalised article dicts from one feed. Never raises."""
    try:
        parsed = fetch_feed(url)
    except Exception as exc:
        st = f"FAIL {type(exc).__name__}"
        feed_report.append({"source": source, "url": url, "domain": domain_label, "status": st, "in_window": 0})
        print(f"    ✖  {source}: {type(exc).__name__}")
        return []

    entries = parsed.get("entries") or []
    if not entries:
        feed_report.append({"source": source, "url": url, "domain": domain_label, "status": "EMPTY", "in_window": 0})
        print(f"    ·  {source}: feed parsed but empty")
        return []

    cutoff = datetime.now(timezone.utc) - timedelta(days=RECENCY_DAYS)
    out, undated = [], 0
    for e in entries:
        link  = (e.get("link") or "").strip()
        title = clean_text(e.get("title"), 240)
        if not title or not is_valid_url(link):
            continue
        dt = entry_datetime(e)
        if dt is None:
            undated += 1
            continue
        if dt < cutoff:
            continue
        summary = clean_text(e.get("summary") or e.get("description") or "")
        # Avoid repeating the exact title as summary (common in Google News RSS)
        if norm_title(summary) and norm_title(summary)[:45] == norm_title(title)[:45]:
            summary = ""
        out.append({
            "title":         title,
            "summary":       summary,
            "source":        source,
            "date":          dt.astimezone(IST).strftime("%d %B %Y"),
            "published_iso": dt.astimezone(timezone.utc).isoformat(),
            "url":           link,
            "significance":  "",
            "lang":          "en",
            "_dt":           dt,
            "_text":         (title + " " + summary).lower(),
        })
    feed_report.append({"source": source, "url": url, "domain": domain_label, "status": "OK", "in_window": len(out)})
    note = f" ({undated} undated skipped)" if undated else ""
    print(f"    ✓  {source}: {len(out)} in window{note}")
    return out

def main():
    started = time.time()
    ts = now_ist()
    print("=" * 66, flush=True)
    print(f"SPATIAL DRIFT — Weekly RSS Harvest  {ts.strftime('%Y-%m-%d %H:%M IST')}", flush=True)
    print(f"window={RECENCY_DAYS}d  max/domain={MAX_PER_DOMAIN}  max/source={MAX_PER_SOURCE}  max/source_global={MAX_PER_SOURCE_GLOBAL}", flush=True)
    print("=" * 66, flush=True)

    # Build ordered fetch jobs so feed_report stays grouped neatly by domain
    jobs = []
    for emoji, label, _ in DOMAINS:
        for source, url in DEDICATED.get(label, []):
            jobs.append((label, f"{emoji} {label}", source, url))
    for source, url in SHARED:
        jobs.append(("__SHARED__", "Shared Science Feeds", source, url))

    # Fetch all feeds concurrently while preserving job order for reporting
    print(f"\n  Fetching {len(jobs)} feeds ({FETCH_WORKERS} concurrent workers)…", flush=True)
    harvested_by_idx = {}
    report_by_idx = {}

    def _run_job(idx, job):
        target, domain_label, source, url = job
        try:
            parsed = fetch_feed(url)
        except Exception as exc:
            st = f"FAIL {type(exc).__name__}"
            return idx, target, [], {"source": source, "url": url, "domain": domain_label, "status": st, "in_window": 0}, f"    ✖  {source}: {type(exc).__name__}"

        entries = parsed.get("entries") or []
        if not entries:
            return idx, target, [], {"source": source, "url": url, "domain": domain_label, "status": "EMPTY", "in_window": 0}, f"    ·  {source}: feed parsed but empty"

        cutoff = datetime.now(timezone.utc) - timedelta(days=RECENCY_DAYS)
        out, undated = [], 0
        for e in entries:
            link  = (e.get("link") or "").strip()
            raw_title = clean_text(e.get("title"), 240)
            pub_source, title = extract_publisher(e, source, raw_title)
            if not title or not is_valid_url(link):
                continue
            if SKIP_TITLE_RE.search(title):
                continue
            dt = entry_datetime(e)
            if dt is None:
                undated += 1
                continue
            if dt < cutoff:
                continue
            summary = clean_text(e.get("summary") or e.get("description") or "")
            if norm_title(summary) and norm_title(summary)[:45] == norm_title(title)[:45]:
                summary = ""
            text_blob = (title + " " + summary).lower()
            src_pat = SOURCE_FILTER.get(source)
            if src_pat and not src_pat.search(text_blob):
                continue
            out.append({
                "title":         title,
                "summary":       summary,
                "source":        pub_source,
                "_feed_source":  source,
                "date":          dt.astimezone(IST).strftime("%d %B %Y"),
                "published_iso": dt.astimezone(timezone.utc).isoformat(),
                "url":           link,
                "significance":  "",
                "lang":          "en",
                "_dt":           dt,
                "_text":         text_blob,
            })
        note = f" ({undated} undated skipped)" if undated else ""
        return idx, target, out, {"source": source, "url": url, "domain": domain_label, "status": "OK", "in_window": len(out)}, f"    ✓  {source}: {len(out)} in window{note}"

    with concurrent.futures.ThreadPoolExecutor(max_workers=FETCH_WORKERS) as ex:
        futures = [ex.submit(_run_job, idx, job) for idx, job in enumerate(jobs)]
        for fut in concurrent.futures.as_completed(futures):
            idx, target, items, rep, line = fut.result()
            harvested_by_idx[idx] = (target, items)
            report_by_idx[idx] = rep
            print(line, flush=True)

    buckets = {label: [] for _, label, _ in DOMAINS}
    shared_items = []
    feed_report.clear()
    for idx in range(len(jobs)):
        target, items = harvested_by_idx[idx]
        feed_report.append(report_by_idx[idx])
        if target == "__SHARED__":
            shared_items.extend(items)
        else:
            buckets[target].extend(items)

    patterns = {label: pattern for _, label, pattern in DOMAINS}
    unrouted = 0
    for item in shared_items:
        placed = False
        for label in ROUTE_ORDER:
            if not re.search(patterns[label], item["_text"]):
                continue
            if label == "Global Geospatial Intelligence" and not re.search(GLOBAL_GEO_TERMS, item["_text"]):
                continue
            excl = DOMAIN_EXCLUSIONS.get(label)
            if excl and excl.search(item["_text"]):
                continue
            buckets[label].append(item)
            placed = True
            break
        if not placed:
            unrouted += 1
    if unrouted:
        print(f"    ·  {unrouted} shared item(s) matched no domain keywords — dropped")

    # 3. rank, cap per source (domain + global), cap per domain, dedupe globally
    seen_url, seen_title = set(), set()
    global_per_source = {}
    results = []
    print("")
    for emoji, label, _ in DOMAINS:
        items = sorted(buckets[label], key=lambda a: a["_dt"], reverse=True)
        picked, per_source, per_gnews = [], {}, {}
        for a in items:
            key_u = a["url"].split("?")[0].rstrip("/")
            key_t = norm_title(a["title"])
            if key_u in seen_url or key_t in seen_title:
                continue
            excl = DOMAIN_EXCLUSIONS.get(label)
            if excl and excl.search(a.get("_text", "")):
                continue
            feed_src = a.get("_feed_source") or a["source"]
            is_gnews = "Google News" in feed_src
            # For Google News aggregator feeds, cap by real publisher (so distinct
            # outlets aren't throttled together) while bounding total per feed query.
            cap_key = a["source"] if is_gnews else feed_src
            if per_source.get(cap_key, 0) >= MAX_PER_SOURCE:
                continue
            if global_per_source.get(cap_key, 0) >= MAX_PER_SOURCE_GLOBAL:
                continue
            if is_gnews and per_gnews.get(feed_src, 0) >= MAX_PER_GNEWS_DOMAIN:
                continue
            seen_url.add(key_u)
            seen_title.add(key_t)
            per_source[cap_key] = per_source.get(cap_key, 0) + 1
            global_per_source[cap_key] = global_per_source.get(cap_key, 0) + 1
            if is_gnews:
                per_gnews[feed_src] = per_gnews.get(feed_src, 0) + 1
            picked.append({k: v for k, v in a.items() if not k.startswith("_")})
            if len(picked) >= MAX_PER_DOMAIN:
                break
        results.append((f"{emoji} {label}", picked))
        print(f"  {emoji} {label}: {len(picked)}")

    # 4. write website JSON + archive + sitemap
    source_summary = {}
    for _, arts in results:
        for a in arts:
            source_summary[a["source"]] = source_summary.get(a["source"], 0) + 1

    total = sum(len(a) for _, a in results)
    payload = {
        "generated_at_ist": ts.strftime("%Y-%m-%d %H:%M:%S IST"),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "generated_iso":    ts.isoformat(),
        "display_date":     ts.strftime("%A, %d %B %Y"),
        "display_time":     ts.strftime("%I:%M %p IST"),
        "cadence":          "weekly",
        "window_days":      RECENCY_DAYS,
        "stats": {
            "total_articles":    total,
            "domains_total":     len(results),
            "domains_with_news": sum(1 for _, a in results if a),
            "unique_sources":    len(source_summary),
            "feeds_total":       len(feed_report),
            "feeds_ok":          sum(1 for f in feed_report if f["status"] == "OK"),
            "elapsed":           f"{int(time.time() - started)}s",
        },
        "source_summary": source_summary,
        "feed_health":    feed_report,
        "domains":        [{"label": lbl, "count": len(arts), "articles": arts} for lbl, arts in results],
    }

    text = json.dumps(payload, ensure_ascii=False, indent=2)
    for d in (DATA_DIR, DOCS_DIR, ARCHIVE_DIR, DOCS_ARCHIVE_DIR):
        d.mkdir(parents=True, exist_ok=True)
    # Full payload (with feed_health) goes to data/ for private inspection
    (DATA_DIR / "articles.json").write_text(text, encoding="utf-8")
    print(f"\n  💾 wrote {total} articles (with feed_health) → data/articles.json")
    snap = ARCHIVE_DIR / f"articles-{ts.strftime('%Y-%m-%d')}.json"
    snap.write_text(text, encoding="utf-8")
    print(f"  📦 archived → {snap.relative_to(ROOT)}")

    # Public payload (no feed_health internals) goes to docs/
    public_payload = {k: v for k, v in payload.items() if k != "feed_health"}
    public_text = json.dumps(public_payload, ensure_ascii=False, indent=2)
    (DOCS_DIR / "articles.json").write_text(public_text, encoding="utf-8")
    print(f"  🌐 wrote public edition → docs/articles.json")

    # Sync public archive browser manifest + snapshots
    ed_count = sync_public_archive()
    print(f"  📚 synced {ed_count} archive edition(s) → docs/archive/index.json")

    update_sitemap(ts.strftime("%Y-%m-%d"))
    print(f"  🗺️  updated → docs/sitemap.xml ({ts.strftime('%Y-%m-%d')})")

    # 5. feed health report
    print("\n  FEED REPORT")
    for f in feed_report:
        flag = "ok " if f["status"] == "OK" else "!! "
        print(f"    {flag}{f['status']:18} {f['in_window']:>3}  {f['source']}")
    dead = [f"{f['source']} ({f['status']})" for f in feed_report if f["status"] != "OK"]

    # 6. Telegram
    if total == 0:
        print("\n  ⚠️  No articles in window — sending nothing. Check the FEED REPORT above.")
        return 0
    messages = build_messages(results, payload)
    if SKIP_TELEGRAM or not (TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID):
        print("\n  ℹ️  Telegram not configured (or SKIP_TELEGRAM=1) — message preview:\n")
        print(messages[0][:1200])
    else:
        for i, m in enumerate(messages, 1):
            ok, info = send_telegram(m)
            print(f"  📨 part {i}/{len(messages)}: {'sent' if ok else 'FAILED ' + str(info)}")
            if len(messages) > 1:
                time.sleep(2)
    if dead:
        print(f"\n  ⚠️  {len(dead)} feed(s) not OK: {', '.join(dead[:10])}")
    print(f"\n  done in {int(time.time() - started)}s")
    return 0

# ----------------------------------------------------------------- telegram ---
def _safe_tg_url(url):
    return url.replace("&", "&amp;").replace('"', "%22")

def _short_tg_title(title, limit=130):
    t = str(title or "").strip()
    if len(t) > limit:
        t = t[:limit].rsplit(" ", 1)[0] + "…"
    return t

def build_messages(results, payload):
    ts = now_ist()
    total = payload["stats"]["total_articles"]
    good  = payload["stats"]["domains_with_news"]
    per_dom = max(1, TELEGRAM_TOP_PER_DOMAIN)

    header = (
        f"🌍 <b>SpatialDrift — Weekly Geospatial Brief</b>\n"
        f"<i>Explore · Analyze · Anticipate</i>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📅 {esc_html(ts.strftime('%d %B %Y'))}  ·  <b>{total}</b> stories across <b>{good}/{len(results)}</b> domains\n"
        f"🔗 <a href=\"{SITE_URL}\">Open full edition ({total} stories)</a>\n"
    )
    footer = (
        f"\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🌐 <b>Read all {total} stories:</b> <a href=\"{SITE_URL}\">SpatialDrift</a>\n"
        f"<i>Updated every Monday · 07:23 AM IST</i>"
    )

    # Build atomic chunks per domain header + individual article lines so splits
    # never cut inside an HTML tag and never exceed Telegram's 4096-char limit.
    chunks = []
    for label, arts in results:
        if not arts:
            continue
        shown = arts[:per_dom]
        extra = len(arts) - len(shown)
        chunks.append(f"\n<b>{esc_html(label)}</b>")
        for i, a in enumerate(shown, 1):
            t = esc_html(_short_tg_title(a["title"]))
            if is_valid_url(a["url"]):
                t = f'<a href="{_safe_tg_url(a["url"])}">{t}</a>'
            chunks.append(f"{i}. {t}\n   <i>{esc_html(a['source'])}</i>")
        if extra > 0:
            chunks.append(f"   <i>+{extra} more on SpatialDrift</i>")

    whole = header + "\n".join(chunks) + "\n" + footer
    if len(whole) <= TELEGRAM_SAFE_LIMIT:
        return [whole]

    msgs = []
    cur = header
    continued_note = "\n\n<i>— continued below ↓</i>"
    part_num = 1
    for line in chunks:
        # Leave room for either footer or continuation note safely under TELEGRAM_SAFE_LIMIT
        reserve = max(len(footer), len(continued_note)) + 20
        # If a single ultra-long article line alone would push over the limit, force plain title
        if len(line) + len(cur) + reserve > TELEGRAM_SAFE_LIMIT:
            if cur.strip() and cur != header and not cur.endswith("━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"):
                msgs.append(cur.rstrip() + continued_note)
                part_num += 1
                cur = (
                    f"🌍 <b>SpatialDrift — Weekly Brief</b> <i>(part {part_num})</i>\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                )
            # Final safeguard if a single chunk itself is unusually long
            if len(line) + len(cur) + reserve > TELEGRAM_SAFE_LIMIT:
                plain = re.sub(r"<[^>]+>", "", line)
                line = esc_html(plain[:600])
        cur += "\n" + line

    msgs.append(cur.rstrip() + "\n" + footer)
    # Hard final guarantee: never return a message >= TELEGRAM_MSG_LIMIT
    safe_msgs = []
    for m in msgs:
        if len(m) < TELEGRAM_MSG_LIMIT:
            safe_msgs.append(m)
        else:
            safe_msgs.append(m[: TELEGRAM_MSG_LIMIT - 80].rsplit("\n", 1)[0] + f"\n\n🌐 <a href=\"{SITE_URL}\">Read full edition</a>")
    return safe_msgs

def send_telegram(text, retries=3):
    api = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    last = None
    for attempt in range(retries + 1):
        try:
            r = requests.post(api, json=payload, timeout=45)
            if r.status_code == 200:
                return True, "ok"
            last = f"HTTP {r.status_code}: {r.text[:200]}"
            if r.status_code == 429:
                wait = int(r.json().get("parameters", {}).get("retry_after", 5)) + 1
                time.sleep(wait)
                continue
        except Exception as exc:
            last = f"{type(exc).__name__}: {exc}"
        if attempt < retries:
            time.sleep(3 + attempt * 3)
    return False, last

if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
