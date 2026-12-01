import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

WEIGHTS = {
    3: ["r", "shiny", "metabolomics", "métabolomique", "lc-ms", "compound discoverer", "omics", "omiques", "multi-omics", "biostatistics", "biostatistiques", "fdr"],
    2: ["python", "microbiology", "microbiologie", "antimicrobial", "antimicrobien", "antifungal", "antifongique", "fungal", "mycology", "mycologie", "git", "docker", "data integration", "bioinformatics", "bioinformatique", "computational biology"],
    1: ["phd", "postdoc", "postdoctoral", "post-doctorant", "ingénieur de recherche", "ingénieur d'études", "linux", "workflow", "reproducible", "reproductible", "clinical", "clinique", "digital health", "pca", "visualization"]
}

# Regex estrita com borda de palavra para evitar falsos positivos como "economics"
STRICT_DOMAIN_REGEX = re.compile(
    r"\b(bioinformatic\w*|bioinformatique|metabolomic\w*|métabolomique|multi-?omics|omics|omiques|computational biolog\w*|biostatistic\w*|biostatistique\w*|r\s*shiny|microbiolog\w*|antimicrobial\w*|antimicrobien\w*|antifongique\w*|mycolog\w*|genomic\w*|génomique|transcriptomic\w*|proteomic\w*)\b",
    re.IGNORECASE
)

# Exclui vagas de estudante (M1/M2/graduação/PhD student), estágios, teses e cargos administrativos/TI genérica
EXCLUDE_TITLE_REGEX = re.compile(
    r"\b(stage|stages|stagiaire|stagiaires|stagaire|internship|internships|intern|trainee|alternance|apprentissage|th[èe]se|phd\s*(student|candidate|fellow\w*|position|project)|doctoral\s*(student|candidate|fellow\w*|position)|doctorant|doctorante|master\s*[12]?\s*(student|thesis|project)?|master'?s\s*(student|thesis)?|msc\s*(student|thesis)?|m[12]\s*student|bachelor\s*(student|thesis)?|undergraduate|graduate\s*(student|intern)|student\s*(assistant|worker|position|job)?|studentermedhj[æa]lper|specialestuderende|[ée]l[èe]ve\w*|[ée]tudiant\w*|sales|account\s*manager|recruiter|customer\s*care|marketing|human\s*resources|front-?end|devops)\b",
    re.IGNORECASE
)

def is_excluded_job(title, desc=""):
    if EXCLUDE_TITLE_REGEX.search(title or ""):
        return True
    intro = (desc or "")[:280]
    if re.search(r"\b(offre\s+de\s+stage|stage\s+m[12]|stage\s+de\s+fin|recherche\s+un\s+stagiaire|internship\s+position|th[èe]se\s+de\s+doctorat|master\s*2\s*student|master'?s\s*student|phd\s*student|student\s*assistant)\b", intro, re.IGNORECASE):
        return True
    return False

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
    if raw_points == 0:
        return 0, []
    score = min(99, round((raw_points / 15) * 100))
    return score, matched

def infer_category(text_low):
    if any(k in text_low for k in ["postdoc", "post-doc", "postdoctoral", "post-doctorant"]):
        return "postdoc"
    if any(k in text_low for k in ["microbiolog", "antimicrobial", "antifungal", "fungal", "mycolog", "pathogen"]):
        return "micro"
    if any(k in text_low for k in ["shiny", "pipeline", "software", "engineer", "ingénieur"]):
        return "rshiny"
    return "omics"

def detect_real_org(text, default_org):
    orgs = [
        ("CNRS", r"\bcnrs\b"),
        ("INSERM", r"\binserm\b"),
        ("Institut Pasteur", r"\bpasteur\b"),
        ("INRAE", r"\binrae\b"),
        ("CEA", r"\bcea\b"),
        ("Institut Curie", r"\bcurie\b"),
        ("Université Côte d'Azur", r"c[ôo]te\s*d['’]azur"),
        ("UCPH / University of Copenhagen", r"(university\s+of\s+copenhagen|\bucph\b|\bcbmr\b)"),
        ("DTU (Technical University of Denmark)", r"\bdtu\b"),
        ("Novo Nordisk", r"novo\s*nordisk")
    ]
    for label, pat in orgs:
        if re.search(pat, text, re.IGNORECASE):
            return label
    return default_org

def fetch_euraxess_rss(country_label, rss_url):
    jobs = []
    try:
        req = urllib.request.Request(rss_url, headers={"User-Agent": "Mozilla/5.0 (BioinfoJobRadar/4.5)"})
        with urllib.request.urlopen(req, timeout=25) as resp:
            xml_data = resp.read()
            root = ET.fromstring(xml_data)
            for item in root.findall(".//item"):
                title = (item.findtext("title") or "").strip()
                link = (item.findtext("link") or "").strip()
                desc = re.sub("<[^<]+?>", " ", item.findtext("description") or "").strip()
                blob = f"{title} {desc}"
                if is_excluded_job(title, desc):
                    continue
                if STRICT_DOMAIN_REGEX.search(blob):
                    score, matched = compute_score(blob)
                    if score < 55:
                        continue
                    jobs.append({
                        "title": title,
                        "org": detect_real_org(blob, f"EURAXESS ({country_label})"),
                        "country": country_label,
                        "category": infer_category(blob.lower()),
                        "cv": "CV Microbiology / AMR & Omics" if "microbiolog" in blob.lower() else "CV Metabolomics & R/Shiny",
                        "link": link,
                        "description": desc[:400],
                        "score": score,
                        "matched": matched,
                        "source": "EURAXESS"
                    })
    except Exception as e:
        print(f"Aviso EURAXESS ({country_label}):", e)
    return jobs

def fetch_sfbi_jobs():
    jobs = []
    rss_urls = [
        "https://www.sfbi.fr/emplois/offres-en-cours/feed",
        "https://www.sfbi.fr/emplois/feed",
        "https://www.sfbi.fr/feed"
    ]
    for url in rss_urls:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (BioinfoJobRadar/4.5)"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                xml_data = resp.read()
                root = ET.fromstring(xml_data)
                for item in root.findall(".//item"):
                    title = (item.findtext("title") or "").strip()
                    link = (item.findtext("link") or "").strip()
                    desc = re.sub("<[^<]+?>", " ", item.findtext("description") or "").strip()
                    blob = f"{title} {desc}"
                    if is_excluded_job(title, desc):
                        continue
                    if title and link:
                        score, matched = compute_score(blob)
                        if score < 55:
                            continue
                        jobs.append({
                            "title": title,
                            "org": detect_real_org(blob, "SFBI France"),
                            "country": "França",
                            "category": infer_category(blob.lower()),
                            "cv": "CV Français (Ingénieur/Postdoc)",
                            "link": link,
                            "description": desc[:400],
                            "score": score,
                            "matched": matched,
                            "source": "SFBI France"
                        })
            if jobs:
                return jobs
        except Exception as e:
            print(f"Aviso SFBI RSS ({url}):", e)

    try:
        req = urllib.request.Request("https://www.sfbi.fr/emplois/offres-en-cours", headers={"User-Agent": "Mozilla/5.0 (BioinfoJobRadar/4.5)"})
        with urllib.request.urlopen(req, timeout=25) as resp:
            html = resp.read().decode("utf-8", errors="ignore")
            matches = re.findall(r'<a[^>]+href=["\'](https?://www\.sfbi\.fr/emplois/[^"\']+|/emplois/[^"\']+)["\'][^>]*>(.*?)</a>', html, re.IGNORECASE | re.DOTALL)
            for href, raw_title in matches:
                title = re.sub("<[^<]+?>", "", raw_title).strip()
                if len(title) < 12 or "offres-en-cours" in href or "archive" in href:
                    continue
                if is_excluded_job(title):
                    continue
                full_link = href if href.startswith("http") else f"https://www.sfbi.fr{href}"
                page_text = title
                external_link = full_link
                try:
                    req_detail = urllib.request.Request(full_link, headers={"User-Agent": "Mozilla/5.0 (BioinfoJobRadar/4.5)"})
                    with urllib.request.urlopen(req_detail, timeout=12) as resp_d:
                        detail_html = resp_d.read().decode("utf-8", errors="ignore")
                        ext_match = re.search(r'href=["\'](https?://(?:emploi\.cnrs\.fr|rh\.inserm\.fr|euraxess\.ec\.europa\.eu|jobs\.pasteur\.fr|jobs\.inrae\.fr)[^"\']+)["\']', detail_html, re.IGNORECASE)
                        if ext_match:
                            external_link = ext_match.group(1)
                        page_text = title + " " + re.sub("<[^<]+?>", " ", detail_html)
                except Exception:
                    pass
                if is_excluded_job(title, page_text):
                    continue
                score, matched = compute_score(page_text)
                if score < 55:
                    continue
                jobs.append({
                    "title": title,
                    "org": detect_real_org(page_text, "SFBI France"),
                    "country": "França",
                    "category": infer_category(page_text.lower()),
                    "cv": "CV Français (Ingénieur/Postdoc)",
                    "link": external_link,
                    "description": page_text[:400],
                    "score": score,
                    "matched": matched,
                    "source": "SFBI / Edital Oficial" if external_link != full_link else "SFBI France"
                })
    except Exception as e:
        print("Aviso SFBI HTML:", e)
    return jobs

def fetch_arbeitnow():
    jobs = []
    for page in [1, 2, 3]:
        url = f"https://www.arbeitnow.com/api/job-board-api?page={page}"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (BioinfoJobRadar/4.5)"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                for item in data.get("data", []):
                    title = item.get("title", "")
                    desc = re.sub("<[^<]+?>", " ", item.get("description", ""))
                    loc = item.get("location", "")
                    blob = f"{title} {desc}"
                    if is_excluded_job(title, desc):
                        continue
                    if STRICT_DOMAIN_REGEX.search(blob):
                        score, matched = compute_score(blob)
                        is_dk = any(c in loc.lower() for c in ["copenhagen", "denmark", "københavn", "lyngby", "søborg"])
                        is_fr = any(c in loc.lower() for c in ["france", "paris", "nice", "lyon", "montpellier", "nantes"])
                        if not (is_dk or is_fr) or score < 55:
                            continue
                        country = "Copenhaga (Dinamarca)" if is_dk else "França"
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
            print(f"Aviso Arbeitnow p.{page}:", e)
    return jobs

def main():
    collected = []
    collected.extend(fetch_sfbi_jobs())
    collected.extend(fetch_euraxess_rss("França", "https://euraxess.ec.europa.eu/jobs/search/rss?keywords=bioinformatics+france"))
    collected.extend(fetch_euraxess_rss("França", "https://euraxess.ec.europa.eu/jobs/search/rss?keywords=metabolomics+france"))
    collected.extend(fetch_euraxess_rss("Copenhaga (Dinamarca)", "https://euraxess.ec.europa.eu/jobs/search/rss?keywords=bioinformatics+denmark"))
    collected.extend(fetch_euraxess_rss("Copenhaga (Dinamarca)", "https://euraxess.ec.europa.eu/jobs/search/rss?keywords=copenhagen+omics"))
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
