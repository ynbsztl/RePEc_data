# -*- coding: utf-8 -*-
import os
import csv
import time

import requests
from bs4 import BeautifulSoup
from tqdm import tqdm
import re
import time


BASE_URL = "https://ideas.repec.org"
SEARCH_URL = BASE_URL + "/cgi-bin/htsearch2"


def read_journals_from_config(config_path):
    if not os.path.exists(config_path):
        raise FileNotFoundError("Config file not found: {config_path}")
    with open(config_path, "r") as f:
        journals = [line.strip() for line in f if line.strip()]
    # 去重并保持顺序
    seen = set()
    deduped = []
    for j in journals:
        if j not in seen:
            seen.add(j)
            deduped.append(j)
    return deduped


def read_journal_urls_from_config(config_path):
    """从配置文件读取期刊名和URL映射。

    配置文件格式：每行 "期刊名|URL"
    """
    if not os.path.exists(config_path):
        raise FileNotFoundError("Config file not found: {config_path}")

    journal_urls = []
    with open(config_path, "r") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "|" in line:
                parts = line.split("|", 1)
                if len(parts) == 2:
                    journal_name = parts[0].strip()
                    url = parts[1].strip()
                    journal_urls.append((journal_name, url))

    return journal_urls


class RepecScraper:
    def __init__(self, session=None):
        self.session = session or requests.Session()
        self.session.headers.update({
            "User-Agent": "Econ-Paper-Search-Scraper/1.0 (+https://ideas.repec.org)",
            "Accept-Language": "en,zh-CN;q=0.8,zh;q=0.7",
        })

    def _get(self, url, params=None):
        for attempt in range(3):
            try:
                resp = self.session.get(url, params=params, timeout=20)
                resp.raise_for_status()
                return resp
            except requests.RequestException:
                if attempt == 2:  # Last attempt
                    raise
                time.sleep(2 ** attempt)  # Exponential backoff

    def extract_article_links_from_serial(self, serial_url, year_from, year_to):
        """从 serial 页面提取指定年份范围内的文章链接。

        serial 页面按分页组织内容，我们需要遍历所有分页页面。
        """
        article_links = []

        # 访问主 serial 页面
        r = self._get(serial_url)
        soup = BeautifulSoup(r.text, "html.parser")

        # 找到所有分页链接
        page_links = []
        # 查找包含分页链接的导航元素（通常有pagination类）
        pagination_navs = soup.select("nav ul.pagination")
        if pagination_navs:
            for nav in pagination_navs:
                links = nav.select("a[href]")
                for link in links:
                    href = link.get("href")
                    text = link.get_text(strip=True)
                    # 匹配数字页码
                    if href and text.isdigit():
                        if href.startswith("http"):
                            page_links.append(href)
                        else:
                            # 相对路径，基于 serial_url 构建
                            base_url = serial_url.rsplit("/", 1)[0] + "/"
                            page_links.append(base_url + href)
        else:
            # 备选：查找所有nav元素
            all_navs = soup.select("nav")
            for nav in all_navs:
                links = nav.select("a[href]")
                for link in links:
                    href = link.get("href")
                    text = link.get_text(strip=True)
                    # 匹配数字页码且包含期刊代码
                    if href and text.isdigit() and 'aecrev' in href:
                        if href.startswith("http"):
                            page_links.append(href)
                        else:
                            # 相对路径，基于 serial_url 构建
                            base_url = serial_url.rsplit("/", 1)[0] + "/"
                            page_links.append(base_url + href)

        # 为已知的多页期刊生成完整分页链接
        base_match = re.search(r'/s/[^/]+/([^/]+)\.html', serial_url)
        if base_match:
            base_name = base_match.group(1)
            tqdm.write("Debug: Processing journal {}, URL: {}".format(base_name, serial_url))

            # 特殊处理已知的多页期刊
            # 格式: URL标识符 -> 最大页数
            # 注意: 如果同一个期刊有多个URL版本，请为每个版本单独设置
            known_multi_page_journals = {
                'aecrev': 54,  # American Economic Review (完整爬取所有54页)
                'ecta': 50,    # Econometrica (估计值)
                'jpolec': 32,  # Journal of Political Economy (估计值)
                'qjecon': 29,  # Quarterly Journal of Economics (估计值)
                'restud': 20,  # Review of Economic Studies (估计值)
                'aejapp': 4,   # American Economic Journal: Applied Economics
                'aejmac': 4,   # American Economic Journal: Macroeconomics
                'biomet': 9,   # Biometrika
                # Economic Journal 的不同出版商版本:
                'oup/econjl': 17,  # Oxford University Press版本 (可能更完整)
                'wly/econjl': 4,  # Wiley版本 (估计值)
                'ecj/econjl': 4,  # Cambridge Journals版本 (估计值)
                # International Economic Review 的不同版本:
                'ier/iecrev': 12,  # 主要版本
                'wly/iecrev': 5,   # Wiley版本 (估计值)
                # Journal of Business and Economic Statistics 的不同版本:
                'taf/jnlbes': 6,   # Taylor & Francis版本
                'bes/jnlbes': 8,   # 另一个版本
                'eee/econom': 28,   # Journal of Econometrics
                'jeclit':7,
                'jecper':11,
                'jetheo':27,
                'inecon':19,
                'jlabec':8,
                'moneco':17,
                'bes/jnlasa':9,
                'taf/jnlasa':12,
                'tpr/jeurec':3,
                'bla/jeurec':2,
                'oup/jeurec':3,
                'ecm/emetrp':17,
                'wly/emetrp':5,
                'jorssb':5,
                'wly/quante':3,
                'rje/randje':5,
                'bla/randje':4,
                'restat':24,
                'publsh':4,
                'aejpol':5,
                'aejmic':4,
                'aerins':2,
                'oup/ajagec':80,
                'wly/ajagec':3,
                'reveco':3,
                'bpeajo':5,
                'cambje':12,
                'cje/issued':15,
                'ecolec':38,
                'emetrv':6,
                'ect/emjrnl':2,
                'wly/emjrnl':1,
                'oup/emjrnl':1,
                'ecm/quante':1,
                'ecdecc':11,
                'oup/ecinqu':9,
                'bla/ecinqu':9,
                'ecpoli':3,
                'joecth':15,
                'ecolet':70,
                'eneeco':39,
                'enreec':15,
                'eecrev':27,
                'erevae':10,
                'expeco':5,
                'gamebe':19,
                'hlthec':18,
                'imfecr':3,
                'indorg':12,
                'istatr':8,
                'jageco':7,
                'wly/japmet':6,
                'jae/japmet':6,
                'jcecon':14,
                'deveco':21,
                'jeborg':36,
                'dyncon':22,
                'jecgro':3,
                'jeeman':14,
                'jhecon':14,
                'jhucap':2,
                'jhriss':12,
                'jindec':9,
                'jinsec':5,
                'jlawec':8,
                'jleorg':5,
                'jlstud':5,
                'mateco':14,
                'jmvana':25,
                'jopoec':8,
                'pubeco':25,
                'jrisku':5,
                'jaerec':3,
                'jorssa':14,
                'jorssc':18,
                'jtsera':10,
                'juecon':13,
                'labeco':11,
                'landec':18,
                'obuest':11,
                'oxecpp':15,
                'pubcho':26,
                'reesec':8,
                'red/issued':7,
                'revinw':11,
                'scandj':6,
                'scjsta':8,
                'sochwe':10,
                'wbecrv':6,
                'eee/agecon':5,
                'bla/agecon':10,
                'caa/jnlage':8,
                'tpr/amjhec':1,
                'ucp/amjhec':2,
                'amlawe':2,
                'cuf/journl':3,
                'annpce':12,
                'reseco':2,
                'oup/apecpp':3,
                'wly/apecpp':3,
                'applec':48,
                'bla/ajarec':8,
                'ags/aareaj':6,
                'bejeap':8,
                'bejmac':4,
                'bejtec':4,
                'buecrs':7,
                'canjag':13,
                'cesifo':3,
                'chieco':12,
                'compst':9,
                'coecpo':9,
                'copoec':3,
                'defpea':6,
                'ecmode':31,
                'ecorec':19,
                'ecosys':6,
                'ecsysr':4,
                'etbull':2,
                'ehbiol':7,
                'ecnphi':7,
                'ecopol':4,
                'ecoedu':16,
                'ecinnt':6,
                'ectrin':2,
                'empeco':18,
                'endeec':6,
                'eujhec':10,
                'poleco':13,
                'ifs/fistud':5,
                'wly/fistud':2,
                'genrir':2,
                'bla/germec':3,
                'bpj/germec':4,
                'hopeec':10,
                'iepoli':5,
                'ijethy':3,
                'jogath':8,
                'ijhcfe':3,
                'ijecbs':4,
                'reveco':25,
                'jirere':1,
                'irlaec':8,
                'jafrec':6,
                'jlaare':7,
                'japsta':20,
                'soceco':14,
                'jbecon':3,
                'jculte':4,
                'kap/jecinq':3,
                'spr/joecin':2,
                'mes/jeciss':30,
                'jecmet':5,
                'jespps':10,
                'jecsur':7,
                'joevec':7,
                'jfamec':5,
                'eee/foreco':2,
                'now/jnljfe':1,
                'jhouse':5,
                'jincot':3,
                'jinste':7,
                'jintdv':15,
                'jmacro':13,
                'gnstxx':5,
                'jpolmo':13,
                'postke':11,
                'jproda':6,
                'jpbect':7,
                'regeco':5,
                'joecag':2,
                'jjieco':6,
                'jtsmet':1,
                'macdyn':9,
                'mgtdec':14,
                'manchs':7,
                'matsoc':13,
                'ntj/journl':7,
                'ucp/nattax':1,
                'netspa':4,
                'ecofin':11,
                'openec':7,
                'oxdevs':4,
                'oxford':7,
                'pacecr':4,
                'pharme':10,
                'quaeco':12,
                'ratsoc':5,
                'resene':6,
                'jrpoli':30,
                'jnlrbe':2,
                'rdevec':9,
                'reecde':3,
                'reveho':5,
                'oup/renvpo':2,
                'ucp/renvpo':1,
                'revind':7,
                'reviec':10,
                'rneart':2,
                'revpoe':7,
                'scotjp':10,
                'soecon':10,
                'specan':3,
                'stataj':7,
                'stapro':48,
                'sndecm':4,
                'wbrobs':3,
                'worlde':18,
                'wpaper':1,
                'ags/agreko':11,
                'taf/ragrxx':2,
                'ags/arerjl':5,
                'cup/agrerw':5,
                'anecst':7,
                'aeapps':1,
                'apeclt':42,
                'aphecp':6,
                'asiaec':3,
                'asiaec':3,
                'atlecj':7,
                'ausecp':8,
                'ausecr':9,
                'bic/journl':2,
                'bpubpo':2,
                'bindes':4,
                'buseco':5,
                'caerpp':4,
                'chinae':5,
                'rcejxx':2,
                'oaefxx':10,
                'compes':7,
                'compec':11,
                'copoec':5,
                'wyz/journl':3,
                'aeqccm':1,
                'decono':3,
                'decfin':3,
                'dyngam':4,
                'eej/eeconj':6,
                'pal/easeco':4,
                'eaeuec':5,
                'jecnmx':3,
                'econpp':1,
                'earnsa':2,
                'ecanpo':14,
                'eso/journl':3,
                'ecopln':7,
                'eis/articl':2,
                'ecnote':3,
                'reroxx':11,
                'ove/journl':2,
                'nos/regioe':6,
                'aen/eeepjl':2,
                'spr/ecogov':3,
                'ecotra':2,
                'jecomi':10,
                'evoice':3,
                'edecon':5,
                'rnp/ecopol':2,
                'ekonom':1,
                'empiri':5,
                'envpol':4,
                'eurase':2,
                'ejeepi':3,
                'ejlwec':6,
                'mhr/finarc':3,
                'fhecpo':2,
                'fnteco':1,
                'jgames':5,
                'glecrv':4,
                'bpj/glecon':3,
                'wsi/gejxxx':2,
                'emf/journl':1,
                'sae/emeeco':2,
                'hpe/journl':3,
                'vrs/intere':1,
                'spr/intere':9,
                'zbw/inteco':9,
                'iaecre':9,
                'intecj':5,
                'cii/cepiie':3,
                'eee/inteco':3,
                'ann/inecon':1,
                'igtrxx':5,
                'ijcome':3,
                'ijhdev':1,
                'ijpoec':5,
                'ijsepp':15,
                'irapec':6,
                'japwor':6,
                'bla/jecrev':4,
                'spr/jecrev':2,
                'iabjlr':2,
                'ags/joaaec':8,
                'cup/jagaec':14,
                'bjafio':2,
                'jaitra':12,
                'cem/jaecon':2,
                'ags/jaecon':1,
                'taf/recsxx':3,
                'asieco':10,
                'jbioec':3,
                'eejocm':2,
                'jcomle':3,
                'jda/journl':6,
                'jecome':1,
                'jeaspp':3,
                'joecas':3,
                'jeduce':6,
                'integr':5,
                'jeicook':3,
                'taf/jecprf':2,
                'taf/jpolrf':2,
                'jgbeco':1,
                'jid/journl':3,
                'epolin':2,
                'jintere':4,
                'jitecd':6,
                'jmi/articl':1,
                'jmedec':3,
                'taf/rjapxx':6,
                'jesaex':1,
                'maneco':1,
                'metroe':5,
                'minecn':3,
                'mjejnl':4,
                'sae/niesru':13,
                'cup/nierev':10,
                'nzecpp':3,
                'pepspp':3,
                'portec':2,
                'pocoec':5,
                'pslqrr':2,
                'reecon':5,
                'retrec':7,
                'revaec':5,
                'ren/journl':2,
                'repspp':1,
                'eee/revfin':3,
                'wly/revfec':4,
                'reorpe':11,
                'eee/rujoec':1,
                'arh/jrujec':1,
                'pre/journl':1,
                'sajeco':15,
                'soueco':3,
                'jnlsbe':1,
                'stagec':3,
                'sefpps':4,
                'miceco':1,
                'ses/arsjes':12,
                'spr/sjecst':1,
                'spr/fosoec':2,
                'taf/fosoec':3,
                'tvecsg':8,
            }

            if base_name in known_multi_page_journals:
                max_page = known_multi_page_journals[base_name]
                page_links = []
                for page_num in range(1, max_page + 1):
                    if page_num == 1:
                        page_links.append(serial_url)
                    else:
                        page_links.append(serial_url.replace('.html', '{}.html'.format(page_num)))
                tqdm.write("Generated {} pages (1 to {}) for {}".format(len(page_links), max_page, base_name))
            else:
                # 对于未知期刊，尝试动态检测分页
                test_url = serial_url.replace('.html', '2.html')
                try:
                    r_test = self._get(test_url)
                    if r_test.status_code == 200:
                        soup_test = BeautifulSoup(r_test.text, "html.parser")
                        max_page = 2
                        nav_links = soup_test.select("nav a[href]")
                        for link in nav_links:
                            text = link.get_text(strip=True)
                            if text.isdigit():
                                try:
                                    page_num = int(text)
                                    max_page = max(max_page, page_num)
                                except ValueError:
                                    pass

                        if max_page > 2:
                            page_links = []
                            for page_num in range(1, max_page + 1):
                                if page_num == 1:
                                    page_links.append(serial_url)
                                else:
                                    page_links.append(serial_url.replace('.html', '{}.html'.format(page_num)))
                            tqdm.write("Dynamically generated {} pages (1 to {}) for {}".format(len(page_links), max_page, base_name))
                except:
                    pass

        # 去重
        page_links = list(set(page_links))

        # 调试：打印找到的分页链接数量
        tqdm.write("Found {} page links for serial: {}".format(len(page_links), serial_url))

        # 遍历每个分页页面
        for page_url in page_links:
            try:
                tqdm.write("Processing page: {}".format(page_url))
                r_page = self._get(page_url)
                soup_page = BeautifulSoup(r_page.text, "html.parser")

                # 查找所有文章链接，通常在列表项中
                article_anchors = soup_page.select("a[href*='/a/']")
                tqdm.write("Found {} potential article anchors in page: {}".format(len(article_anchors), page_url))

                # 处理所有文章链接
                for anchor in article_anchors:
                    href = anchor.get("href")
                    if href:
                        if href.startswith("http"):
                            article_links.append(href)
                        else:
                            article_links.append(BASE_URL + href)

                time.sleep(1.0)  # 避免请求过快
            except Exception as e:
                tqdm.write("Error processing page {}: {}".format(page_url, str(e)))
                continue

        # 去重
        seen = set()
        deduped = []
        for url in article_links:
            if url not in seen:
                seen.add(url)
                deduped.append(url)
        return deduped


    def fetch_detail(self, url):
        r = self._get(url)
        soup = BeautifulSoup(r.text, "html.parser")

        def get_text(sel_list):
            for sel in sel_list:
                el = soup.select_one(sel)
                if el:
                    text = el.get_text(" ", strip=True)
                    if text:
                        return text
            return None

        # 解析字段（针对 IDEAS 典型页面结构做多种备选选择器，尽量兼容）
        title = get_text(["h1", "#title", ".title"])  # 标题

        # 作者：从 "Author" heading 下的 "Listed:" 部分提取
        authors = None
        author_header = soup.find("h2", string="Author")
        if author_header:
            # 查找接下来的内容
            next_el = author_header.find_next_sibling()
            if next_el:
                listed_items = next_el.select("li")
                if listed_items:
                    author_names = [item.get_text(strip=True) for item in listed_items]
                    authors = "; ".join(author_names)

        # 如果上面的方法没找到，尝试备选方法
        if not authors:
            a_nodes = soup.select(".author, .authors a, .authors, a[href*='/e/']")
            if a_nodes:
                authors = "; ".join(sorted({a.get_text(" ", strip=True) for a in a_nodes if a.get_text(strip=True)})) or None

        # 摘要：从 "Abstract" heading 之后提取
        abstract = None
        abstract_header = soup.find("h2", string="Abstract")
        if abstract_header:
            # 查找下一个兄弟元素
            next_el = abstract_header.find_next_sibling()
            if next_el and next_el.name in ['p', 'div']:
                abstract = next_el.get_text(" ", strip=True)

        # 如果上面的方法没找到，尝试备选选择器
        if not abstract:
            abstract = get_text(["#abstract", ".abstract", "section.abstract"])

        # JEL 通常在包含 "JEL" 标签的区域
        jel = None
        jel_label = soup.find(string=lambda s: isinstance(s, str) and "JEL" in s)
        if jel_label:
            parent = jel_label.parent if hasattr(jel_label, "parent") else None
            if parent:
                jel_text = parent.get_text(" ", strip=True)
                jel = jel_text.replace("JEL:", "").strip() if "JEL:" in jel_text else jel_text

        # 年份：从 URL 或页面文本中提取
        year = None
        # 首先尝试从 URL 中提取（如 v115y2025i10）
        url_match = re.search(r'y(\d{4})', url)
        if url_match:
            year = url_match.group(1)
        else:
            # 备选：从页面文本中查找年份
            text_sample = soup.get_text(" ", strip=True)
            m = re.search(r"\b(19|20)\d{2}\b", text_sample)
            if m:
                year = m.group(0)

        # 期刊名：从 URL 路径中提取代码并尝试映射
        journal = None
        url_match = re.search(r'/a/([^/]+)/', url)
        if url_match:
            journal_code = url_match.group(1)
            # 简单的期刊代码到名称映射
            journal_map = {
                'aecrev': 'American Economic Review',
                'ecta': 'Econometrica',
                'jpolec': 'Journal of Political Economy',
                'qjecon': 'Quarterly Journal of Economics',
                'restud': 'Review of Economic Studies'
            }
            journal = journal_map.get(journal_code, journal_code)

        # 如果还是没找到，从 citation 中提取（在提取 citation 之后再处理）
        # 这个逻辑会在 citation 提取之后补充

        # bib_handle：从页面文本中查找 Handle 信息
        bib_handle = None
        full_text = soup.get_text(" ", strip=True)
        handle_match = re.search(r'Handle:\s*(RePEc:[^,\s]+)', full_text)
        if handle_match:
            bib_handle = handle_match.group(1)

        # bib_note：目前为空，保持兼容性
        bib_note = None

        # citation：从 Suggested Citation 部分提取
        citation = None
        citation_header = soup.find("h2", string="Suggested Citation")
        if citation_header:
            # 查找接下来的 div 或其他容器元素
            next_el = citation_header.find_next_sibling()
            if next_el and next_el.name in ['div', 'p']:
                citation_text = next_el.get_text(" ", strip=True)
                # 提取到 Handle: 之前的部分作为 citation
                if "Handle:" in citation_text:
                    citation = citation_text.split("Handle:")[0].strip()
                else:
                    citation = citation_text

        # 如果期刊名称还是代码形式，尝试从 citation 中提取
        if journal and journal in ['aea', 'ecta', 'jpolec', 'qjecon', 'restud'] and citation:
            # 尝试从 citation 中提取期刊名称
            # citation 格式通常是：作者, 年份.\n"标题","期刊名称", ...
            try:
                # 分割引号部分
                parts = citation.split('"')
                if len(parts) >= 3:
                    # 第二个引号后的部分应该包含期刊名称
                    journal_part = parts[2].strip()
                    if ',' in journal_part:
                        extracted_journal = journal_part.split(',')[0].strip()
                        # 检查提取的期刊名称是否合理
                        if (extracted_journal and len(extracted_journal) > 5 and
                            not any(char in extracted_journal for char in ['\n', '\r', '"', "'"])):
                            journal = extracted_journal
            except:
                pass

        return {
            "title": title,
            "authors": authors,
            "abstract": abstract,
            "bib_handle": bib_handle,
            "bib_note": bib_note,
            "url": url,
            "year": year,
            "journal": journal,
            "citation": citation,
        }


def ensure_dirs():
    data_dir = os.path.join(os.path.dirname(__file__), "..", "Data")
    if not os.path.exists(data_dir):
        os.makedirs(data_dir)


def _open_csv_append(csv_path):
    """Open CSV in append mode, create header if file not exists or empty.

    Returns (writer, file_handle). Caller is responsible for closing file_handle.
    """
    header = ["title", "authors", "abstract", "bib_handle", "bib_note", "url", "year", "journal", "citation"]
    csv_dir = os.path.dirname(csv_path)
    if not os.path.exists(csv_dir):
        os.makedirs(csv_dir)
    file_exists = os.path.exists(csv_path)
    f = open(csv_path, "a")
    writer = csv.DictWriter(f, fieldnames=header, quoting=csv.QUOTE_MINIMAL, doublequote=True)
    need_header = True
    if file_exists:
        try:
            need_header = os.path.getsize(csv_path) == 0
        except Exception:
            need_header = True
    if not file_exists or need_header:
        writer.writeheader()
        f.flush()
    return writer, f


def run(journal_urls_config_path,
        out_file=os.path.join("Data", "papers_all.csv")):
    ensure_dirs()
    journal_urls = read_journal_urls_from_config(journal_urls_config_path)
    scraper = RepecScraper()

    # 统一输出路径为项目根目录/Data
    project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    out_file_abs = os.path.join(project_root, out_file)

    writer, f = _open_csv_append(out_file_abs)

    written = 0
    flush_every = 1  # 每条写入后立即 flush，做到"爬取一条更新一条"

    try:
        for journal_name, serial_url in tqdm(journal_urls, desc="Journals"):
            # 不限制年份，爬取所有可用内容
            links = scraper.extract_article_links_from_serial(serial_url, year_from=1900, year_to=2100)
            kept = 0
            for url in tqdm(links, leave=False, desc="Items"):
                try:
                    item = scraper.fetch_detail(url)
                    time.sleep(0.5)  # 在获取详情后也增加延迟

                    # 处理citation字段中的换行符，替换为分号避免CSV格式问题
                    citation = item.get("citation") or ""
                    if citation:
                        citation = citation.replace('\n', '; ')

                    row = {
                        "title": item.get("title") or None,
                        "authors": item.get("authors") or None,
                        "abstract": item.get("abstract") or None,
                        "bib_handle": item.get("bib_handle") or None,
                        "bib_note": item.get("bib_note") or None,
                        "url": item.get("url") or None,
                        "year": item.get("year") or None,
                        "journal": item.get("journal") or journal_name,  # 使用解析到的期刊或默认值
                        "citation": citation,
                    }

                    writer.writerow(row)
                    written += 1
                    kept += 1

                    if written % flush_every == 0:
                        f.flush()
                except Exception:
                    # 单条失败跳过，继续下一个
                    continue
            # 每个期刊结束后打印一次统计，辅助定位问题
            tqdm.write("Journal='{}': parsed={}, total_written={}".format(journal_name, kept, written))
    finally:
        # 最后确保落盘
        try:
            f.flush()
        finally:
            f.close()


if __name__ == "__main__":
    project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    config = os.path.join(project_root, "config", "journal_urls.txt")
    run(journal_urls_config_path=config)

