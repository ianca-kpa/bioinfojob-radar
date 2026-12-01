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

# Exclui estágios (M1/M2/graduação), teses de doutorado (você já tem PhD!) e cargos administrativos/TI genérica
EXCLUDE_TITLE_REGEX = re.compile(
    r"\b(stage|stages|stagiaire|stagiaires|stagaire|internship|internships|intern|trainee|alternance|apprentissage|th[èe]se|phd\s*position|doctorant|doctorante|[ée]tudiant\w*|sales|account\s*manager|recruiter|customer\s*care|marketing|human\s*resources|front-?end|devops)\b",
    re.IGNORECASE
)

def is_excluded_job(title, desc=""):
    if EXCLUDE_TITLE_REGEX.search(title or ""):
        return True
    # Verifica também os primeiros 220 caracteres da descrição para pegar vagas onde "stage/internship" aparece no subtítulo
    intro = (desc or "")[:220]
    if re.search(r"\b(offre\s+de\s+stage|stage\s+m[12]|stage\s+de\s+fin|recherche\s+un\s+stagiaire|internship\s+position|th[èe]se\s+de\s+doctorat)\b", intro, re.IGNORECASE):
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

def detect_real_org(text, fallback_org):
    orgs = [
        ("CNRS", r"\bCNRS\b"),
        ("INSERM", r"\bINSERM\b"),
        ("Institut Pasteur", r"\bPasteur\b"),
        ("INRAE", r"\bINRAE\b"),
        ("Institut Curie", r"\bCurie\b"),
        ("University of Copenhagen (UCPH)", r"\b(University of Copenhagen|UCPH|CBMR|Københavns Universitet)\b"),
        ("DTU (Technical University of Denmark)", r"\b(DTU|Biosustain|Technical University of Denmark)\b"),
        ("Novo Nordisk", r"\bNovo Nordisk\b"),
        ("Novonesis", r"\bNovonesis\b"),
        ("Statens Serum Institut (SSI)", r"\bStatens Serum Institut\b"),
        ("Université Côte d'Azur", r"\b(Côte d'Azur|IPMC)\b"),
        ("Nantes Université", r"\bNantes\b"),
    ]
    for label, pat in orgs:
        if re.search(pat, text, re.IGNORECASE):
            return label
    return fallback_org

def fetch_euraxess_search(country_label, search_url):
    jobs = []
    try:
        req = urllib.request.Request(search_url, headers={"User-Agent": "Mozilla/5.0 (BioinfoJobRadar/5.0)"})
        with urllib.request.urlopen(req, timeout=25) as resp:
            html = resp.read().decode("utf-8", errors="ignore")
            # Extrai links de vagas individuais do novo portal EURAXESS (/jobs/123456)
            matches = re.findall(r'<a[^>]+href=["\'](/jobs/\d+|https://euraxess\.ec\.europa\.eu/jobs/\d+)["\'][^>]*>(.*?)</a>', html, re.IGNORECASE | re.DOTALL)
            for href, raw_title in matches:
                title = re.sub("<[^<]+?>", " ", raw_title).strip()
                title = re.sub(r"\s+", " ", title)
                if len(title) < 12 or is_excluded_job(title):
                    continue
                full_link = href if href.startswith("http") else f"https://euraxess.ec.europa.eu{href}"
                page_text = title
                try:
                    req_d = urllib.request.Request(full_link, headers={"User-Agent": "Mozilla/5.0 (BioinfoJobRadar/5.0)"})
                    with urllib.request.urlopen(req_d, timeout=12) as resp_d:
                        page_text = title + " " + re.sub("<[^<]+?>", " ", resp_d.read().decode("utf-8", errors="ignore"))
                except Exception:
                    pass
                if is_excluded_job(title, page_text):
                    continue
                score, matched = compute_score(page_text)
                if score < 55:
                    continue
                jobs.append({
                    "title": title,
                    "org": detect_real_org(page_text, f"EURAXESS ({country_label})"),
                    "country": country_label,
                    "category": infer_category(page_text.lower()),
                    "cv": "CV Microbiology / AMR & Omics" if "microbiolog" in page_text.lower() else "CV Metabolomics & R/Shiny",
                    "link": full_link,
                    "description": page_text[:400],
                    "score": score,
                    "matched": matched,
                    "source": "EURAXESS Portal"
                })
    except Exception as e:
        print(f"Aviso EURAXESS HTML ({country_label}):", e)
    return jobs

def fetch_academic_positions(country_label, search_url):
    jobs = []
    try:
        req = urllib.request.Request(search_url, headers={"User-Agent": "Mozilla/5.0 (BioinfoJobRadar/5.0)"})
        with urllib.request.urlopen(req, timeout=25) as resp:
            html = resp.read().decode("utf-8", errors="ignore")
            matches = re.findall(r'<a[^>]+href=["\'](/ad/[^"\']+|https://academicpositions\.com/ad/[^"\']+)["\'][^>]*>(.*?)</a>', html, re.IGNORECASE | re.DOTALL)
            for href, raw_title in matches:
                title = re.sub("<[^<]+?>", " ", raw_title).strip()
                title = re.sub(r"\s+", " ", title)
                if len(title) < 12 or is_excluded_job(title):
                    continue
                full_link = href if href.startswith("http") else f"https://academicpositions.com{href}"
                page_text = title
                try:
                    req_d = urllib.request.Request(full_link, headers={"User-Agent": "Mozilla/5.0 (BioinfoJobRadar/5.0)"})
                    with urllib.request.urlopen(req_d, timeout=12) as resp_d:
                        page_text = title + " " + re.sub("<[^<]+?>", " ", resp_d.read().decode("utf-8", errors="ignore"))
                except Exception:
                    pass
                if is_excluded_job(title, page_text):
                    continue
                score, matched = compute_score(page_text)
                if score < 55:
                    continue
                jobs.append({
                    "title": title,
                    "org": detect_real_org(page_text, f"Academic Positions ({country_label})"),
                    "country": country_label,
                    "category": infer_category(page_text.lower()),
                    "cv": "CV Microbiology / AMR & Omics" if "microbiolog" in page_text.lower() else "CV Metabolomics & R/Shiny",
                    "link": full_link,
                    "description": page_text[:400],
                    "score": score,
                    "matched": matched,
                    "source": "Academic Positions"
                })
    except Exception as e:
        print(f"Aviso AcademicPositions ({country_label}):", e)
    return jobs

def fetch_sfbi_jobs():
    jobs = []
    try:
        req = urllib.request.Request("https://www.sfbi.fr/emplois/offres-en-cours", headers={"User-Agent": "Mozilla/5.0 (BioinfoJobRadar/5.0)"})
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
                official_external_link = full_link
                try:
                    req_detail = urllib.request.Request(full_link, headers={"User-Agent": "Mozilla/5.0 (BioinfoJobRadar/5.0)"})
                    with urllib.request.urlopen(req_detail, timeout=12) as resp_d:
                        detail_html = resp_d.read().decode("utf-8", errors="ignore")
                        page_text = title + " " + re.sub("<[^<]+?>", " ", detail_html)
                        # Tenta capturar link direto para o edital oficial (CNRS, INSERM, Pasteur, EURAXESS, etc.) se citado na vaga
                        ext_match = re.search(r'href=["\'](https?://(?:emploi\.cnrs\.fr|rh\.inserm\.fr|euraxess\.ec\.europa\.eu|jobs\.inrae\.fr|.*pasteur\.fr|.*curie\.fr)[^"\']+)["\']', detail_html, re.IGNORECASE)
                        if ext_match:
                            official_external_link = ext_match.group(1)
                except Exception:
                    pass
                if is_excluded_job(title, page_text):
                    continue
                score, matched = compute_score(page_text)
                if score < 55:
                    continue
                real_org = detect_real_org(page_text, "SFBI / Instituto Francês")
                jobs.append({
                    "title": title,
                    "org": real_org,
                    "country": "França",
                    "category": infer_category(page_text.lower()),
                    "cv": "CV Français (Ingénieur/Postdoc)",
                    "link": official_external_link,
                    "description": page_text[:400],
                    "score": score,
                    "matched": matched,
                    "source": "SFBI -> Edital Oficial" if official_external_link != full_link else "SFBI France"
                })
    except Exception as e:
        print("Aviso SFBI HTML:", e)
    return jobs

def fetch_arbeitnow():
    jobs = []
    for page in [1, 2, 3]:
        url = f"https://www.arbeitnow.com/api/job-board-api?page={page}"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (BioinfoJobRadar/4.0)"})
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
    # 1. Portais da Dinamarca / Copenhaga (UCPH, DTU, CBMR, EURAXESS DK, Academic Positions DK)
    collected.extend(fetch_euraxess_search("Copenhaga (Dinamarca)", "https://euraxess.ec.europa.eu/jobs/search?keywords=bioinformatics&f%5B0%5D=job_country%3A776"))
    collected.extend(fetch_euraxess_search("Copenhaga (Dinamarca)", "https://euraxess.ec.europa.eu/jobs/search?keywords=metabolomics&f%5B0%5D=job_country%3A776"))
    collected.extend(fetch_academic_positions("Copenhaga (Dinamarca)", "https://academicpositions.com/find-jobs?locations%5B0%5D=Copenhagen%2C%20Denmark&q=bioinformatics"))
    collected.extend(fetch_academic_positions("Copenhaga (Dinamarca)", "https://academicpositions.com/find-jobs?locations%5B0%5D=Denmark&q=metabolomics"))

    # 2. Portais da França (EURAXESS FR, Academic Positions FR, SFBI + Editais CNRS/INSERM/Pasteur)
    collected.extend(fetch_euraxess_search("França", "https://euraxess.ec.europa.eu/jobs/search?keywords=bioinformatics&f%5B0%5D=job_country%3A784"))
    collected.extend(fetch_euraxess_search("França", "https://euraxess.ec.europa.eu/jobs/search?keywords=metabolomics&f%5B0%5D=job_country%3A784"))
    collected.extend(fetch_academic_positions("França", "https://academicpositions.com/find-jobs?locations%5B0%5D=France&q=bioinformatics"))
    collected.extend(fetch_sfbi_jobs())

    # 3. APIs Europeias Abertas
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
    print(f"Salvo vagas.json com {len(payload['jobs'])} vagas reais de múltiplos portais.")

if __name__ == "__main__":
    main()
