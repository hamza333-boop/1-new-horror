import streamlit as st
import requests
from datetime import datetime, timedelta
import re
from io import StringIO
import csv

# ==============================
# CONFIG
# ==============================
API_KEY = "AIzaSyDsbHeo-ELkhih7CqA8f1TByD26tVCaFjA"
YOUTUBE_SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"
YOUTUBE_VIDEO_URL  = "https://www.googleapis.com/youtube/v3/videos"
YOUTUBE_CHANNEL_URL = "https://www.googleapis.com/youtube/v3/channels"

ALLOWED_LANGUAGES = {"en", "pt", "es", "de"}  # English, Portuguese, Spanish, German

# ---------- helpers ----------
def parse_iso8601_duration(s: str) -> int:
    """
    Parse ISO-8601 duration like 'PT3M20S', 'PT1H2M', 'PT45S', 'P1DT2H' → seconds.
    No external libs needed.
    """
    if not s or not isinstance(s, str):
        return 0
    # Ensure both 'P...T' and 'PT...' work
    # Pattern allows optional days, hours, minutes, seconds
    pattern = re.compile(
        r"^P(?:(?P<days>\d+)D)?(?:T(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?(?:(?P<seconds>\d+)S)?)?$"
    )
    m = pattern.match(s)
    if not m:
        return 0
    days = int(m.group("days") or 0)
    hours = int(m.group("hours") or 0)
    minutes = int(m.group("minutes") or 0)
    seconds = int(m.group("seconds") or 0)
    return days*86400 + hours*3600 + minutes*60 + seconds

def safe_int(v, default=0):
    try:
        return int(v)
    except Exception:
        return default

# ==============================
# APP
# ==============================
st.title("🔎 YouTube Viral Topics Tool (No Shorts + Pro Filters)")

# Input Fields
days = st.number_input("Enter Days to Search (1-30):", min_value=1, max_value=30, value=5)

# Keywords (as given)
keywords = [
    "mysterious missing person case unsolved", "unsolved disappearance cold case 1950s",
    "girl vanished mysteriously story", "dark family secret revealed true story",
    "family hidden crimes documentary", "shocking family history mystery",
    "true dark family secrets uncovered", "orphanage horror real events",
    "religious school disappearance case", "claustrophobic convent secret exposed",
    "serial killer family history true", "family of killers real story",
    "multiple murder family case", "serial killer siblings uncovered",
    "reddit crime", "reddit horror story"
]

# ==============================
# FETCH DATA
# ==============================
if st.button("🚀 Fetch Data"):
    try:
        start_date = (datetime.utcnow() - timedelta(days=int(days))).isoformat("T") + "Z"
        results = []
        seen_video_ids = set()

        for keyword in keywords:
            with st.spinner(f"Searching: {keyword}"):
                search_params = {
                    "part": "snippet",
                    "q": keyword,
                    "type": "video",
                    "order": "viewCount",
                    "publishedAfter": start_date,
                    "maxResults": 5,
                    "key": API_KEY,
                    # NOTE: Can't pass multiple languages here; we'll filter after fetch.
                }

                search_resp = requests.get(YOUTUBE_SEARCH_URL, params=search_params)
                search_data = search_resp.json()
                items = search_data.get("items", [])
                if not items:
                    continue

                # Collect video IDs (avoid duplicates across keywords)
                video_ids = []
                for it in items:
                    vid = it.get("id", {}).get("videoId")
                    if vid and vid not in seen_video_ids:
                        video_ids.append(vid)

                if not video_ids:
                    continue

                # --- Get video details (snippet + statistics + contentDetails for duration/lang) ---
                v_params = {
                    "part": "statistics,snippet,contentDetails",
                    "id": ",".join(video_ids),
                    "key": API_KEY,
                }
                v_resp = requests.get(YOUTUBE_VIDEO_URL, params=v_params)
                v_data = v_resp.json()
                v_items = v_data.get("items", [])
                if not v_items:
                    continue

                # Build channel ID set from video details (more reliable)
                channel_ids = list({vi["snippet"]["channelId"] for vi in v_items if "snippet" in vi})
                if not channel_ids:
                    continue

                # --- Get channel statistics (subscriberCount) ---
                c_params = {
                    "part": "statistics",
                    "id": ",".join(channel_ids),
                    "key": API_KEY,
                }
                c_resp = requests.get(YOUTUBE_CHANNEL_URL, params=c_params)
                c_data = c_resp.json()
                c_items = c_data.get("items", [])

                # Map: channelId -> subscriberCount (skip hidden)
                channel_subs = {}
                for c in c_items:
                    cid = c.get("id")
                    stats = c.get("statistics", {}) or {}
                    if stats.get("hiddenSubscriberCount"):
                        # If hidden, we can't verify 3000+, so skip
                        continue
                    subs = safe_int(stats.get("subscriberCount"), 0)
                    if cid:
                        channel_subs[cid] = subs

                # --- Filter & collect ---
                for v in v_items:
                    vid = v.get("id")
                    if not vid or vid in seen_video_ids:
                        continue

                    snippet = v.get("snippet", {}) or {}
                    cdetails = v.get("contentDetails", {}) or {}
                    vstats = v.get("statistics", {}) or {}

                    # duration > 60 sec (exclude shorts)
                    dur_sec = parse_iso8601_duration(cdetails.get("duration", "PT0S"))
                    if dur_sec <= 60:
                        continue

                    # language filter
                    lang = (snippet.get("defaultAudioLanguage")
                            or snippet.get("defaultLanguage")
                            or "unknown")
                    lang = lang.split("-")[0] if isinstance(lang, str) else "unknown"
                    if lang not in ALLOWED_LANGUAGES:
                        continue

                    # channel subs >= 3000
                    ch_id = snippet.get("channelId")
                    subs = channel_subs.get(ch_id, 0)
                    if subs < 3000:
                        continue

                    # Passed all filters → add
                    seen_video_ids.add(vid)
                    results.append({
                        "Title": snippet.get("title", "N/A"),
                        "Description": (snippet.get("description") or "")[:200],
                        "URL": f"https://www.youtube.com/watch?v={vid}",
                        "Views": safe_int(vstats.get("viewCount"), 0),
                        "Subscribers": subs,
                        "Language": lang,
                        "DurationSec": dur_sec,
                        "PublishedAt": snippet.get("publishedAt", "")
                    })

        # ==============================
        # DISPLAY
        # ==============================
        if results:
            # sort by views desc
            results.sort(key=lambda x: x["Views"], reverse=True)
            st.success(f"✅ Found {len(results)} videos matching your filters.")

            # nice list
            for r in results:
                mins, secs = divmod(r["DurationSec"], 60)
                st.markdown(
                    f"**🎬 Title:** {r['Title']}  \n"
                    f"**📝 Description:** {r['Description']}  \n"
                    f"**🌍 Language:** {r['Language']}  \n"
                    f"**⏱ Duration:** {mins} min {secs} sec  \n"
                    f"**🔗 URL:** [Watch Video]({r['URL']})  \n"
                    f"**👀 Views:** {r['Views']:,}  \n"
                    f"**👤 Subscribers:** {r['Subscribers']:,}  \n"
                    f"**📅 Published:** {r['PublishedAt']}"
                )
                st.write("---")

            # CSV export
            csv_buf = StringIO()
            writer = csv.DictWriter(csv_buf, fieldnames=list(results[0].keys()))
            writer.writeheader()
            writer.writerows(results)
            st.download_button(
                label="⬇️ Download CSV",
                data=csv_buf.getvalue().encode("utf-8"),
                file_name="youtube_results.csv",
                mime="text/csv"
            )
        else:
            st.warning("⚠️ No results found for your filters.")

    except Exception as e:
        st.error(f"❌ Error: {e}")
