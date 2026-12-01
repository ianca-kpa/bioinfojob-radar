import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime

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

# Detecta avisos explícitos de vaga encerrada ou expirada
EXPIRED_STATUS_REGEX = re.compile(
    r"\b(offre\s+pourvue|poste\s+pourvu|candidatures?\s+closes?|date\s+limite\s+d[ée]pass[ée]e|expired|position\s+filled|no\s+longer\s+(accepting|available)|offer\s+is\s+no\s+longer|application\s+closed|deadline\s+has\s+passed|stillingen\s+er\s+besat|ans[øo]gningsfristen\s+er\s+udl[øo]bet|page\s+non\s+trouv[ée]e|offre\s+expir[ée]e)\b",
    re.IGNORECASE
)

OFFICIAL_PORTAL_DOMAINS = [
    ("CNRS Oficial", r"emploi\.cnrs\.fr"),
    ("INSERM Oficial", r"rh\.inserm\.fr"),
    ("EURAXESS Oficial", r"euraxess\.ec\.europa\.eu"),
    ("Institut Pasteur Oficial", r"(?:jobs|emploi)\.pasteur\.fr"),
    ("INRAE Oficial", r"jobs\.inrae\.fr"),
    ("ABG Oficial", r"(?:emploi|www)\.abg\.asso\.fr"),
    ("CEA Oficial", r"emploi\.cea\.fr"),
    ("UCPH Oficial", r"employment\.ku\.dk"),
    ("DTU Oficial", r"(?:career|www)\.dtu\.dk"),
]

def verify_original_portal(url):
    """
    Entra no portal oficial (CNRS, INSERM, EURAXESS, Pasteur, INRAE, ABG, etc.)
    para confirmar se o edital ainda está aberto, extrair o texto e o prazo real.
    Retorna (is_active: bool, official_text: str, source_label: str).
    """
    source_label = "Portal Oficial"
    for label, dom_pat in OFFICIAL_PORTAL_DOMAINS:
        if re.search(dom_pat, url, re.IGNORECASE):
            source_label = label
            break

    try:
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) BioinfoJobRadar/5.0",
                "Accept-Language": "en-US,en;q=0.9,fr;q=0.8,da;q=0.7"
            }
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            status_code = getattr(resp, "status", 200)
            if status_code in (404, 410):
                return False, "", source_label
            raw_html = resp.read().decode("utf-8", errors="ignore")
            clean_text = re.sub("<[^<]+?>", " ", raw_html)
            clean_text = re.sub(r"\s+", " ", clean_text).strip()

            # Verifica se o portal oficial indica vaga fechada ou prazo vencido
            if EXPIRED_STATUS_REGEX.search(clean_text):
                return False, clean_text, source_label
            if is_expired_job("", clean_text):
                return False, clean_text, source_label

            return True, clean_text, source_label
    except urllib.error.HTTPError as e:
        if e.code in (404, 410):
            return False, "", source_label
        # Em caso de bloqueio anti-bot (403), mantém a vaga mas sem texto extra
        return True, "", source_label
    except Exception:
        return True, "", source_label

MONTHS_MAP = {
    "jan": 1, "january": 1, "janvier": 1, "januar": 1,
    "feb": 2, "february": 2, "février": 2, "fevrier": 2, "februar": 2,
    "mar": 3, "march": 3, "mars": 3, "marts": 3,
    "apr": 4, "april": 4, "avril": 4,
    "may": 5, "mai": 5, "maj": 5,
    "jun": 6, "june": 6, "juin": 6, "juni": 6,
    "jul": 7, "july": 7, "juillet": 7, "juli": 7,
    "aug": 8, "august": 8, "août": 8, "aout": 8,
    "sep": 9, "sept": 9, "september": 9, "septembre": 9,
    "oct": 10, "october": 10, "octobre": 10, "oktober": 10,
    "nov": 11, "november": 11, "novembre": 11,
    "dec": 12, "december": 12, "décembre": 12, "decembre": 12
}

def is_expired_job(title, desc="", pub_date_str="", max_age_days=35):
    now = datetime.now(timezone.utc)
    blob = f"{title or ''} {desc or ''}"
    if EXPIRED_STATUS_REGEX.search(blob):
        return True

    # 1. Verifica idade do item no RSS/API (descarta vagas com mais de 35 dias)
    if pub_date_str:
        try:
            dt = parsedate_to_datetime(pub_date_str)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            if (now - dt) > timedelta(days=max_age_days):
                return True
        except Exception:
            try:
                ts = int(pub_date_str)
                dt = datetime.fromtimestamp(ts, tz=timezone.utc)
                if (now - dt) > timedelta(days=max_age_days):
                    return True
            except Exception:
                pass

    # 2. Procura prazos explícitos no texto (Deadline / Date limite / Ansøgningsfrist)
    deadline_ctx = re.findall(
        r"(?:deadline|closing\s*date|apply\s*by|applications?\s*(?:must\s*be\s*)?(?:submitted|received)\s*by|before|date\s*limite(?:\s*de\s*candidature)?|fin\s*des\s*candidatures|cl[ôo]ture|d[ée]p[ôo]t\s*des\s*candidatures|ans[øo]gningsfrist)[^\n.;]{0,55}",
        blob,
        re.IGNORECASE
    )
    for snippet in deadline_ctx:
        # Formato ISO: 2026-11-15
        m_iso = re.search(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b", snippet)
        if m_iso:
            try:
                d = datetime(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)), tzinfo=timezone.utc)
                if d + timedelta(days=1) < now:
                    return True
            except ValueError:
                pass
        # Formato DD/MM/YYYY ou DD.MM.YYYY ou DD-MM-YYYY
        m_eu = re.search(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](20\d{2})\b", snippet)
        if m_eu:
            try:
                d = datetime(int(m_eu.group(3)), int(m_eu.group(2)), int(m_eu.group(1)), tzinfo=timezone.utc)
                if d + timedelta(days=1) < now:
                    return True
            except ValueError:
                pass
        # Formato textual dia-mês-ano: 15 November 2026 ou 15. december 2026 ou 1er décembre 2026
        m_txt = re.search(r"\b(\d{1,2})(?:er|st|nd|rd|th|\.)?\s+(?:of\s+)?([a-zA-Zéûô]+)\.?\s*,?\s*(20\d{2})\b", snippet)
        if m_txt and m_txt.group(2).lower() in MONTHS_MAP:
            try:
                d = datetime(int(m_txt.group(3)), MONTHS_MAP[m_txt.group(2).lower()], int(m_txt.group(1)), tzinfo=timezone.utc)
                if d + timedelta(days=1) < now:
                    return True
            except ValueError:
                pass
        # Formato textual mês-dia-ano: November 15, 2026
        m_us = re.search(r"\b([a-zA-Zéûô]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?\s*,?\s*(20\d{2})\b", snippet)
        if m_us and m_us.group(1).lower() in MONTHS_MAP:
            try:
                d = datetime(int(m_us.group(3)), MONTHS_MAP[m_us.group(1).lower()], int(m_us.group(2)), tzinfo=timezone.utc)
                if d + timedelta(days=1) < now:
                    return True
            except ValueError:
                pass

    return False

def extract_application_deadline(title, desc=""):
    blob = f"{title or ''} {desc or ''}"
    deadline_ctx = re.findall(
        r"(?:deadline|closing\s*date|apply\s*by|date\s*limite(?:\s*de\s*candidature)?|fin\s*des\s*candidatures|ans[øo]gningsfrist)[^\n.;]{0,55}",
        blob,
        re.IGNORECASE
    )
    for snippet in deadline_ctx:
        m_iso = re.search(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b", snippet)
        if m_iso:
            return f"{int(m_iso.group(3)):02d}/{int(m_iso.group(2)):02d}/{m_iso.group(1)}"
        m_eu = re.search(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](20\d{2})\b", snippet)
        if m_eu:
            return f"{int(m_eu.group(1)):02d}/{int(m_eu.group(2)):02d}/{m_eu.group(3)}"
        m_txt = re.search(r"\b(\d{1,2})(?:er|st|nd|rd|th|\.)?\s+(?:of\s+)?([a-zA-Zéûô]+)\.?\s*,?\s*(20\d{2})\b", snippet)
        if m_txt and m_txt.group(2).lower() in MONTHS_MAP:
            return f"{int(m_txt.group(1)):02d}/{MONTHS_MAP[m_txt.group(2).lower()]:02d}/{m_txt.group(3)}"
        m_us = re.search(r"\b([a-zA-Zéûô]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?\s*,?\s*(20\d{2})\b", snippet)
        if m_us and m_us.group(1).lower() in MONTHS_MAP:
            return f"{int(m_us.group(2)):02d}/{MONTHS_MAP[m_us.group(1).lower()]:02d}/{m_us.group(3)}"
    return ""

        blob,
        re.IGNORECASE
    )
    for snippet in deadline_ctx:
        # Formato ISO: 2026-11-15
        m_iso = re.search(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b", snippet)
        if m_iso:
            try:
                d = datetime(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)), tzinfo=timezone.utc)
                if d + timedelta(days=1) < now:
                    return True
            except ValueError:
                pass
        # Formato DD/MM/YYYY ou DD.MM.YYYY
        m_eu = re.search(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](20\d{2})\b", snippet)
        if m_eu:
            try:
                d = datetime(int(m_eu.group(3)), int(m_eu.group(2)), int(m_eu.group(1)), tzinfo=timezone.utc)
                if d + timedelta(days=1) < now:
                    return True
            except ValueError:
                pass
        # Formato textual: 15 November 2026 ou November 15, 2026
        m_txt = re.search(r"\b(\d{1,2})\s+([a-zA-Zéûô]+)\s+(20\d{2})\b", snippet)
        if m_txt and m_txt.group(2).lower() in MONTHS_MAP:
            try:
                d = datetime(int(m_txt.group(3)), MONTHS_MAP[m_txt.group(2).lower()], int(m_txt.group(1)), tzinfo=timezone.utc)
                if d + timedelta(days=1) < now:
                    return True
            except ValueError:
                pass

    return False

def is_excluded_job(title, desc="", pub_date_str=""):
    if EXCLUDE_TITLE_REGEX.search(title or ""):
        return True
    full_text = f"{title or ''} {desc or ''}"
    # Verifica no corpo completo da oferta (ex: campos "Type de poste : Stage" da SFBI)
    if re.search(
        r"\b(type\s*(de\s*)?(poste|contrat|offre)\s*[:\-]?\s*stage|offre\s+de\s+stage|stage\s+(de\s+)?m[12]|stage\s+de\s+fin|gratification\s+(de\s+stage|l[ée]gale)|convention\s+de\s+stage|recherche\s+un\s+stagiaire|internship\s+position|th[èe]se\s+de\s+doctorat|sujet\s+de\s+th[èe]se|master\s*[12]\s*student|master'?s\s*student|phd\s*student|student\s*assistant)\b",
        full_text,
        re.IGNORECASE
    ):
        return True
    if is_expired_job(title, desc, pub_date_str):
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
        ("UCPH / University of Copenhagen", r"(university\s+of\s+copenhagen|k[øo]benhavns\s+universitet|\bucph\b|\bcbmr\b)"),
        ("DTU (Technical University of Denmark)", r"\bdtu\b"),
        ("Novo Nordisk", r"novo\s*nordisk"),
        ("Novonesis", r"\bnovonesis\b"),
        ("Statens Serum Institut (SSI)", r"statens\s+serum\s+institut|\bssi\b"),
        ("Lund University (Medicon Valley)", r"lund\s+university")
    ]
    for label, pat in orgs:
        if re.search(pat, text, re.IGNORECASE):
            return label
    return default_org

def fetch_jobindex_cph():
    jobs = []
    queries = ["bioinformatics", "metabolomics", "omics", "biostatistics"]
    for q in queries:
        rss_url = f"https://www.jobindex.dk/jobsoegning/storkoebenhavn.rss?q={q}"
        try:
            req = urllib.request.Request(rss_url, headers={"User-Agent": "Mozilla/5.0 (BioinfoJobRadar/4.6)"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                xml_data = resp.read()
                root = ET.fromstring(xml_data)
                for item in root.findall(".//item"):
                    title = (item.findtext("title") or "").strip()
                    link = (item.findtext("link") or "").strip()
                    pub_date = (item.findtext("pubDate") or "").strip()
                    desc = re.sub("<[^<]+?>", " ", item.findtext("description") or "").strip()
                    blob = f"{title} {desc}"
                    if is_excluded_job(title, desc, pub_date):
                        continue
                    score, matched = compute_score(blob)
                    if score < 50:
                        continue
                    jobs.append({
                        "title": title,
                        "org": detect_real_org(blob, "Jobindex Copenhagen"),
                        "country": "Copenhaga (Dinamarca)",
                        "category": infer_category(blob.lower()),
                        "cv": "CV Microbiology / AMR & Omics" if "microbiolog" in blob.lower() else "CV Metabolomics & R/Shiny",
                        "link": link,
                        "description": desc[:400],
                        "deadline": extract_application_deadline(title, desc),
                        "score": score,
                        "matched": matched,
                        "source": "Jobindex CPH"
                    })
        except Exception as e:
            print(f"Aviso Jobindex ({q}):", e)
    return jobs

def fetch_ucph_vacancies():
    jobs = []
    url = "https://employment.ku.dk/all-vacancies/"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (BioinfoJobRadar/4.6)"})
        with urllib.request.urlopen(req, timeout=25) as resp:
            html = resp.read().decode("utf-8", errors="ignore")
            links = re.findall(r'<a[^>]+href=["\']([^"\']*show-vacancy[^"\']*|https?://employment\.ku\.dk/[^"\']+)["\'][^>]*>(.*?)</a>', html, re.IGNORECASE | re.DOTALL)
            for href, raw_title in links:
                title = re.sub("<[^<]+?>", "", raw_title).strip()
                if len(title) < 12 or is_excluded_job(title):
                    continue
                if STRICT_DOMAIN_REGEX.search(title):
                    full_link = href if href.startswith("http") else f"https://employment.ku.dk{href}"
                    score, matched = compute_score(title + " Postdoc Bioinformatics Omics")
                    jobs.append({
                        "title": title,
                        "org": "University of Copenhagen (UCPH)",
                        "country": "Copenhaga (Dinamarca)",
                        "category": infer_category(title.lower()),
                        "cv": "CV Metabolomics & R/Shiny",
                        "link": full_link,
                        "description": title,
                        "deadline": extract_application_deadline(title, ""),
                        "score": max(65, score),
                        "matched": matched or ["Bioinformatics", "Postdoc"],
                        "source": "UCPH Oficial"
                    })
    except Exception as e:
        print("Aviso UCPH:", e)
    return jobs

def fetch_academic_positions_cph():
    jobs = []
    urls = [
        "https://academicpositions.com/find-jobs?locations%5B0%5D=Copenhagen%2C%20Denmark&q=bioinformatics",
        "https://academicpositions.com/find-jobs?locations%5B0%5D=Copenhagen%2C%20Denmark&q=omics"
    ]
    for url in urls:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (BioinfoJobRadar/4.6)"})
            with urllib.request.urlopen(req, timeout=25) as resp:
                html = resp.read().decode("utf-8", errors="ignore")
                matches = re.findall(r'<a[^>]+href=["\'](/ad/[^"\']+)["\'][^>]*>(.*?)</a>', html, re.IGNORECASE | re.DOTALL)
                for href, raw_title in matches:
                    title = re.sub("<[^<]+?>", "", raw_title).strip()
                    if len(title) < 12 or is_excluded_job(title):
                        continue
                    if STRICT_DOMAIN_REGEX.search(title):
                        score, matched = compute_score(title + " Postdoc Copenhagen")
                        jobs.append({
                            "title": title,
                            "org": detect_real_org(title, "Copenhagen / Medicon Valley"),
                            "country": "Copenhaga (Dinamarca)",
                            "category": infer_category(title.lower()),
                            "cv": "CV Metabolomics & R/Shiny",
                            "link": f"https://academicpositions.com{href}",
                            "description": title,
                            "deadline": extract_application_deadline(title, ""),
                            "score": max(60, score),
                            "matched": matched or ["Bioinformatics"],
                            "source": "Academic Positions CPH"
                        })
        except Exception as e:
            print("Aviso Academic Positions CPH:", e)
    return jobs

def fetch_academic_positions_fr():
    jobs = []
    urls = [
        "https://academicpositions.com/find-jobs?locations%5B0%5D=France&q=bioinformatics",
        "https://academicpositions.com/find-jobs?locations%5B0%5D=France&q=metabolomics"
    ]
    for url in urls:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (BioinfoJobRadar/5.1)"})
            with urllib.request.urlopen(req, timeout=25) as resp:
                html = resp.read().decode("utf-8", errors="ignore")
                matches = re.findall(r'<a[^>]+href=["\'](/ad/[^"\']+)["\'][^>]*>(.*?)</a>', html, re.IGNORECASE | re.DOTALL)
                for href, raw_title in matches:
                    title = re.sub("<[^<]+?>", "", raw_title).strip()
                    if len(title) < 12 or is_excluded_job(title):
                        continue
                    if STRICT_DOMAIN_REGEX.search(title):
                        score, matched = compute_score(title + " Postdoc Bioinformatics France")
                        jobs.append({
                            "title": title,
                            "org": detect_real_org(title, "Academic Positions France"),
                            "country": "França",
                            "category": infer_category(title.lower()),
                            "cv": "CV Français (Ingénieur/Postdoc)",
                            "link": f"https://academicpositions.com{href}",
                            "description": title,
                            "deadline": extract_application_deadline(title, ""),
                            "score": max(60, score),
                            "matched": matched or ["Bioinformatics"],
                            "source": "Academic Positions FR"
                        })
        except Exception as e:
            print("Aviso Academic Positions FR:", e)
    return jobs

def fetch_abg_france():
    jobs = []
    urls = [
        "https://emploi.abg.asso.fr/offre-emploi/recherche?q=bioinformatique",
        "https://emploi.abg.asso.fr/offre-emploi/recherche?q=bioinformatics"
    ]
    for url in urls:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (BioinfoJobRadar/5.1)"})
            with urllib.request.urlopen(req, timeout=25) as resp:
                html = resp.read().decode("utf-8", errors="ignore")
                matches = re.findall(r'<a[^>]+href=["\'](/offre-emploi/[^"\']+)["\'][^>]*>(.*?)</a>', html, re.IGNORECASE | re.DOTALL)
                for href, raw_title in matches:
                    title = re.sub("<[^<]+?>", "", raw_title).strip()
                    if len(title) < 12 or "recherche" in href or is_excluded_job(title):
                        continue
                    if STRICT_DOMAIN_REGEX.search(title):
                        full_link = f"https://emploi.abg.asso.fr{href}"
                        score, matched = compute_score(title + " PhD Postdoc France")
                        jobs.append({
                            "title": title,
                            "org": detect_real_org(title, "ABG Intelli'agence (PhD)"),
                            "country": "França",
                            "category": infer_category(title.lower()),
                            "cv": "CV Français (Ingénieur/Postdoc)",
                            "link": full_link,
                            "description": title,
                            "deadline": extract_application_deadline(title, ""),
                            "score": max(60, score),
                            "matched": matched or ["Bioinformatics"],
                            "source": "ABG Oficial"
                        })
        except Exception as e:
            print("Aviso ABG France:", e)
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
                    pub_date = (item.findtext("pubDate") or "").strip()
                    desc = re.sub("<[^<]+?>", " ", item.findtext("description") or "").strip()
                    blob = f"{title} {desc}"
                    if is_excluded_job(title, desc, pub_date):
                        continue
                    if title and link:
                        score, matched = compute_score(blob)
                        if score < 55:
                            continue
    # 2. Fallback: extrai links diretos da página de ofertas da SFBI e cruza com o portal original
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
                external_link = full_link
                source_name = "SFBI France"
                try:
                    req_detail = urllib.request.Request(full_link, headers={"User-Agent": "Mozilla/5.0 (BioinfoJobRadar/5.0)"})
                    with urllib.request.urlopen(req_detail, timeout=12) as resp_d:
                        detail_html = resp_d.read().decode("utf-8", errors="ignore")
                        ext_match = re.search(
                            r'href=["\'](https?://(?:emploi\.cnrs\.fr|rh\.inserm\.fr|euraxess\.ec\.europa\.eu|(?:jobs|emploi)\.pasteur\.fr|jobs\.inrae\.fr|(?:emploi|www)\.abg\.asso\.fr|emploi\.cea\.fr|employment\.ku\.dk|(?:career|www)\.dtu\.dk)[^"\']+)["\']',
                            detail_html,
                            re.IGNORECASE
                        )
                        sfbi_text = title + " " + re.sub("<[^<]+?>", " ", detail_html)
                        if is_excluded_job(title, sfbi_text):
                            continue

                        if ext_match:
                            candidate_url = ext_match.group(1)
                            is_active, official_text, official_label = verify_original_portal(candidate_url)
                            if not is_active:
                                print(f"Descartada (fechada na fonte original {official_label}): {title}")
                                continue
                            external_link = candidate_url
                            source_name = f"{official_label} (via SFBI)"
                            page_text = f"{sfbi_text} {official_text}"
                        else:
                            page_text = sfbi_text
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
                    "deadline": extract_application_deadline(title, page_text),
                    "score": score,
                    "matched": matched,
                    "source": source_name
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
                    created_at = str(item.get("created_at", ""))
                    blob = f"{title} {desc}"
                    if is_excluded_job(title, desc, created_at):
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
                            "deadline": extract_application_deadline(title, desc),
                            "score": score,
                            "matched": matched,
                            "source": "Arbeitnow API"
                        })
        except Exception as e:
            print(f"Aviso Arbeitnow p.{page}:", e)
    return jobs

def fetch_euraxess_rss(country_label, rss_url):
    jobs = []
    try:
        req = urllib.request.Request(rss_url, headers={"User-Agent": "Mozilla/5.0 (BioinfoJobRadar/4.6)"})
        with urllib.request.urlopen(req, timeout=25) as resp:
            xml_data = resp.read()
            root = ET.fromstring(xml_data)
            for item in root.findall(".//item"):
                title = (item.findtext("title") or "").strip()
                link = (item.findtext("link") or "").strip()
                pub_date = (item.findtext("pubDate") or "").strip()
                desc = re.sub("<[^<]+?>", " ", item.findtext("description") or "").strip()
                blob = f"{title} {desc}"
                if is_excluded_job(title, desc, pub_date):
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
                        "deadline": extract_application_deadline(title, desc),
                        "score": score,
                        "matched": matched,
                        "source": "EURAXESS"
                    })
    except Exception as e:
        print(f"Aviso EURAXESS ({country_label}):", e)
    return jobs

def main():
    collected = []
    # Fontes primárias rápidas (antes da moderação da SFBI)
    collected.extend(fetch_academic_positions_fr())
    collected.extend(fetch_abg_france())
    collected.extend(fetch_jobindex_cph())
    collected.extend(fetch_ucph_vacancies())
    collected.extend(fetch_academic_positions_cph())
    # EURAXESS (França & Dinamarca)
    collected.extend(fetch_euraxess_rss("França", "https://euraxess.ec.europa.eu/jobs/search/rss?keywords=bioinformatics+france"))
    collected.extend(fetch_euraxess_rss("França", "https://euraxess.ec.europa.eu/jobs/search/rss?keywords=metabolomics+france"))
    collected.extend(fetch_euraxess_rss("Copenhaga (Dinamarca)", "https://euraxess.ec.europa.eu/jobs/search/rss?keywords=bioinformatics+denmark"))
    collected.extend(fetch_euraxess_rss("Copenhaga (Dinamarca)", "https://euraxess.ec.europa.eu/jobs/search/rss?keywords=copenhagen+omics"))
    # Agregadores e APIs complementares
    collected.extend(fetch_sfbi_jobs())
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
