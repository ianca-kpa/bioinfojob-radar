import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

WEIGHTS = {
    3: ["r", "shiny", "metabolomics", "lc-ms", "compound discoverer", "omics", "multi-omics", "biostatistics", "fdr"],
    2: ["python", "microbiology", "antimicrobial", "antifungal", "fungal", "mycology", "git", "docker", "data integration", "bioinformatics", "computational biology"],
    1: ["phd", "postdoc", "postdoctoral", "linux", "workflow", "reproducible", "clinical", "digital health", "pca", "visualization"]
}

# Regex estrita com borda de palavra para evitar falsos positivos como "economics"
STRICT_DOMAIN_REGEX = re.compile(
    r"\b(bioinformatic\w*|metabolomic\w*|multi-?omics|omics|computational biolog\w*|biostatistic\w*|r\s*shiny|microbiolog\w*|antimicrobial\w*|mycolog\w*|genomic\w*|transcriptomic\w*|proteomic\w*)\b",
    re.IGNORECASE
)

def compute_score(text):
    text_low = text.lower()
    matched = []
    raw_points = 0
    for weight, terms in WEIGHTS.items():
        for term in terms:
            pattern = r"\b" + re.escape(term) + r"\b"
            if re.search(pattern, text_low):
                matched.append(term)
                raw_points += weight
    score = min(99, max(30, round((raw_points / 16) * 100)))
    return score, matched

def infer_category(text_low):
    if any(k in text_low for k in ["postdoc", "post-doc", "postdoctoral", "post-doctorant"]):
        return "postdoc"
    if any(k in text_low for k in ["microbiolog", "antimicrobial", "antifungal", "fungal", "mycolog", "pathogen"]):
        return "micro"
    if any(k in text_low for k in ["shiny", "pipeline", "software", "engineer", "ingénieur"]):
        return "rshiny"
    return "omics"

def fetch_euraxess_rss(country_label, rss_url):
    jobs = []
    try:
        req = urllib.request.Request(rss_url, headers={"User-Agent": "Mozilla/5.0 (BioinfoJobRadar/3.0)"})
        with urllib.request.urlopen(req, timeout=25) as resp:
            xml_data = resp.read()
            root = ET.fromstring(xml_data)
            for item in root.findall(".//item"):
                title = (item.findtext("title") or "").strip()
                link = (item.findtext("link") or "").strip()
                desc = re.sub("<[^<]+?>", " ", item.findtext("description") or "").strip()
                blob = f"{title} {desc}"
                if STRICT_DOMAIN_REGEX.search(blob):
                    score, matched = compute_score(blob)
                    jobs.append({
                        "title": title,
                        "org": f"EURAXESS ({country_label})",
                        "country": country_label,
                        "category": infer_category(blob.lower()),
                        "cv": "CV Microbiology / AMR & Omics" if "microbiolog" in blob.lower() else "CV Metabolomics & R/Shiny",
                        "link": link,
                        "description": desc[:400],
                        "score": score,
                        "matched": matched,
                        "source": "EURAXESS RSS"
                    })
    except Exception as e:
        print(f"Aviso EURAXESS ({country_label}):", e)
    return jobs

def fetch_sfbi_rss():
    jobs = []
    urls = ["https://www.sfbi.fr/emplois/offres-en-cours/feed", "https://www.sfbi.fr/emplois/feed", "https://www.sfbi.fr/feed"]
    for url in urls:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (BioinfoJobRadar/3.0)"})
            with urllib.request.urlopen(req, timeout=25) as resp:
                xml_data = resp.read()
                root = ET.fromstring(xml_data)
                for item in root.findall(".//item"):
                    title = (item.findtext("title") or "").strip()
                    link = (item.findtext("link") or "").strip()
                    desc = re.sub("<[^<]+?>", " ", item.findtext("description") or "").strip()
                    blob = f"{title} {desc}"
                    score, matched = compute_score(blob)
                    jobs.append({
                        "title": title,
                        "org": "SFBI France",
                        "country": "França",
                        "category": infer_category(blob.lower()),
                        "cv": "CV Français (Ingénieur/Postdoc)",
                        "link": link,
                        "description": desc[:400],
                        "score": score,
                        "matched": matched,
                        "source": "SFBI RSS"
                    })
            if jobs:
                break
        except Exception as e:
            print(f"Aviso SFBI RSS ({url}):", e)
    return jobs

def fetch_arbeitnow():
    jobs = []
    url = "https://www.arbeitnow.com/api/job-board-api"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (BioinfoJobRadar/3.0)"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            for item in data.get("data", []):
                title = item.get("title", "")
                desc = re.sub("<[^<]+?>", " ", item.get("description", ""))
                loc = item.get("location", "")
                blob = f"{title} {desc}"
                if STRICT_DOMAIN_REGEX.search(blob):
                    score, matched = compute_score(blob)
                    is_dk = any(c in loc.lower() for c in ["copenhagen", "denmark", "københavn", "lyngby", "søborg"])
                    is_fr = any(c in loc.lower() for c in ["france", "paris", "nice", "lyon", "montpellier", "nantes"])
                    if not (is_dk or is_fr or item.get("remote")):
                        continue
                    country = "Copenhaga (Dinamarca)" if is_dk else ("França" if is_fr else f"Europa Remoto ({loc})")
                    jobs.append({
                        "title": title,
                        "org": item.get("company_name", "European Employer"),
                        "country": country,
                        "category": infer_category(blob.lower()),
                        "cv": "CV Metabolomics & R/Shiny",
                        "link": item.get("url", ""),
                        "description": desc[:400],
                        "score": score,
                        "matched": matched,
                        "source": "Arbeitnow API"
                    })
    except Exception as e:
        print("Aviso Arbeitnow:", e)
    return jobs

def main():
    collected = []
    collected.extend(fetch_sfbi_rss())
    collected.extend(fetch_euraxess_rss("França", "https://euraxess.ec.europa.eu/jobs/search/rss?f%5B0%5D=job_country%3A784&keywords=bioinformatics"))
    collected.extend(fetch_euraxess_rss("França", "https://euraxess.ec.europa.eu/jobs/search/rss?f%5B0%5D=job_country%3A784&keywords=metabolomics"))
    collected.extend(fetch_euraxess_rss("Copenhaga (Dinamarca)", "https://euraxess.ec.europa.eu/jobs/search/rss?f%5B0%5D=job_country%3A776&keywords=bioinformatics"))
    collected.extend(fetch_euraxess_rss("Copenhaga (Dinamarca)", "https://euraxess.ec.europa.eu/jobs/search/rss?f%5B0%5D=job_country%3A776&keywords=metabolomics"))
    collected.extend(fetch_arbeitnow())

    seen = set()
    unique_jobs = []
    for j in collected:
        key = j["link"] or j["title"].lower()
        if key and key not in seen:
            seen.add(key)
            unique_jobs.append(j)

    unique_jobs.sort(key=lambda x: x["score"], reverse=True)
    payload = {
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "count": len(unique_jobs),
        "jobs": unique_jobs[:60]
    }
    with open("vagas.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"Salvo vagas.json com {len(payload['jobs'])} vagas reais.")

if __name__ == "__main__":
    main()