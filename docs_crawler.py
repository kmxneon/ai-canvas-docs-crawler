import os
import time
import requests
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

# 1. 추가 작성한 로컬 문서를 입력하는 리스트
## 파일 내 형식은 반드시 아래와 같이 작성해야 합니다.
## # 노드 이름 (예: # 고급 크롤링)
## ## 섹션 이름 (예: ## 추가 유의사항)
## 내용...
EXTRA_DOC_FILES = ["extra_knowledge.txt"]

# 2. 대상 사이트별 설정
today_str = time.strftime("%Y%m%d")
TARGET_CONFIGS = {
    "cloud": {
        "sitemap_url": "https://docs.ai-canvas.io/sitemap.xml",
        "output_filename": f"cloud_nodes_knowledge_{today_str}.md",
        "title": "# AI Canvas 노드 정보 지식베이스 - Cloud Ver.\n\n",
        "mode": "static",
        "url_replace": None,
    },
    "lottewellfood": {
        "sitemap_url": "https://docs-ai-canvas.lottewellfood.com/sitemap.xml",
        "output_filename": f"lottewellfood_nodes_knowledge_{today_str}.md",
        "title": "# AI Canvas 노드 정보 지식베이스 - LottewellFood Ver.\n\n",
        "mode": "dynamic",
        "url_replace": ("https://ai-canvas.io", "https://docs-ai-canvas.lottewellfood.com"),
    }
}

def load_extra_docs(file_list):
    """
    로컬 txt 파일들을 읽어 딕셔너리 형태로 파싱합니다.
    형태: { "노드 이름": { "섹션 이름": "내용", ... }, ... }
    """
    extra_docs_dict = {}
    
    for filepath in file_list:
        if os.path.exists(filepath):
            with open(filepath, "r", encoding="utf-8") as f:
                lines = f.readlines()
                
            current_node = None
            current_section = None
            section_content = []

            def save_current_section():
                if current_node and current_section:
                    content_str = "\n".join(section_content).strip()
                    if content_str:
                        if current_section in extra_docs_dict.setdefault(current_node, {}):
                            extra_docs_dict[current_node][current_section] += f"\n\n{content_str}"
                        else:
                            extra_docs_dict[current_node][current_section] = content_str

            for line in lines:
                if line.startswith("# "):
                    save_current_section()
                    current_node = line[2:].strip()
                    current_section = None
                    section_content = []
                elif line.startswith("## "):
                    save_current_section()
                    current_section = line[3:].strip()
                    section_content = []
                else:
                    if current_node and current_section:
                        section_content.append(line.rstrip("\n"))
                        
            save_current_section() # 마지막 섹션 저장
            print(f"[정보] 로컬 파일 탐지 및 파싱 완료: {filepath}")
        else:
            print(f"  └ [경고] 로컬 파일 없음: {filepath}")
            
    return extra_docs_dict


def get_node_urls(config):
    """사이트맵 수집 및 URL 전처리"""
    res = requests.get(config["sitemap_url"])
    if res.status_code != 200:
        return []
    
    soup = BeautifulSoup(res.content, "xml")
    urls = [loc.text for loc in soup.find_all("loc") if "/nodes/" in loc.text]
    
    if config["url_replace"]:
        old_domain, new_domain = config["url_replace"]
        urls = [u.replace(old_domain, new_domain) for u in urls]
        
    return urls


def parse_html_to_markdown(html, url, extra_docs_dict=None):
    """HTML을 마크다운으로 추출하고 로컬 추가 문서를 병합"""
    if extra_docs_dict is None:
        extra_docs_dict = {}
        
    soup = BeautifulSoup(html, "html.parser")
    container = soup.find("div", class_="theme-doc-markdown")
    if not container:
        return None

    title_el = container.find("h1")
    title = title_el.get_text(strip=True) if title_el else "제목 없음"
    
    summary = ""
    header_el = container.find("header")
    if header_el and header_el.find_next_sibling("p"):
        summary = header_el.find_next_sibling("p").get_text(strip=True)

    extracted_data = {}
    for h2 in container.find_all("h2"):
        h2_text = h2.get_text(strip=True).replace("\u200b", "")
        if h2_text:
            section_content = []
            for sibling in h2.find_next_siblings():
                if sibling.name in ["h2", "hr"]:
                    break
                if sibling.name in ["h3", "h4"]:
                    section_content.append(f"{'#' * int(sibling.name[1])} {sibling.get_text(strip=True).replace('\u200b', '')}")
                elif sibling.name == "p":
                    section_content.append(sibling.get_text(strip=True))
                elif sibling.name in ["ul", "ol"]:
                    for idx, li in enumerate(sibling.find_all("li", recursive=False), 1):
                        prefix = f"{idx}. " if sibling.name == "ol" else "- "
                        section_content.append(f"{prefix}{li.get_text(strip=True)}")
                elif sibling.name == "div":
                    classes = sibling.get("class", [])
                    if any(c in classes for c in ["theme-code-block", "codeBlockContainer_Ckt0"]):
                        code_el = sibling.find("code")
                        if code_el:
                            for br in code_el.find_all("br"): br.replace_with("\n")
                            section_content.append(f"```javascript\n{code_el.get_text().strip()}\n```")
                    elif any(c.startswith("theme-admonition") for c in classes):
                        heading = sibling.find(class_=lambda c: c and "admonitionHeading" in c)
                        content = sibling.find(class_=lambda c: c and "admonitionContent" in c)
                        h_text = heading.get_text(strip=True) if heading else "참고"
                        if content:
                            c_text = "\n".join([child.get_text(strip=True) for child in content.children if child.get_text(strip=True)])
                            section_content.append(f"> **{h_text}**\n> {c_text.replace('\n', '\n> ')}")
            
            extracted_data[h2_text] = "\n".join(section_content)

    # --- [수정된 부분] 로컬 텍스트 파일 매칭 및 삽입 로직 ---
    if title in extra_docs_dict:
        for sec_name, sec_content in extra_docs_dict[title].items():
            if sec_name in extracted_data and extracted_data[sec_name]:
                # 이미 원본 HTML에 동일한 섹션이 있으면 하단에 내용 추가
                extracted_data[sec_name] += f"\n\n{sec_content}"
            else:
                # 원본에 없는 새로운 섹션("추가 유의사항" 등)이면 새로 생성
                extracted_data[sec_name] = sec_content

    # 마크다운 렌더링
    md = f"# {title}\n"
    if summary: md += f"**요약**: {summary}\n\n"
    
    # 원본 페이지의 섹션 순서대로 출력 후, 로컬에서 추가된 새 섹션들 출력
    for sec, content in extracted_data.items():
        if content:
            md += f"## {sec}\n{content}\n\n"
            
    md += f"**참고 링크**: {url}\n\n---\n\n"
    return md


def fetch_html(url, mode, page=None):
    if mode == "static":
        res = requests.get(url, timeout=10)
        return res.text if res.status_code == 200 else None
    elif mode == "dynamic" and page:
        try:
            page.goto(url, timeout=15000)
            page.wait_for_selector("div.theme-doc-markdown", timeout=10000)
            return page.content()
        except Exception:
            return None


def run_crawler(target_key):
    config = TARGET_CONFIGS[target_key]
    urls = get_node_urls(config)
    
    # 추가 문서 파싱하여 딕셔너리로 받아오기
    extra_docs_dict = load_extra_docs(EXTRA_DOC_FILES)
    
    print(f"[{target_key.upper()}] 총 {len(urls)}개 URL 수집 시작")

    browser, page = None, None
    playwright_ctx = None
    
    if config["mode"] == "dynamic":
        playwright_ctx = sync_playwright().start()
        browser = playwright_ctx.chromium.launch(headless=True)
        page = browser.new_page()

    # 대상 사이트별 폴더(예: ./cloud/, ./lottewellfood/)에 저장
    output_dir = os.path.join(".", target_key)
    os.makedirs(output_dir, exist_ok=True)
    output_path = os.path.join(output_dir, config["output_filename"])

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(config["title"])
        for idx, url in enumerate(urls, 1):
            html = fetch_html(url, config["mode"], page)
            if html:
                md = parse_html_to_markdown(html, url, extra_docs_dict)
                if md: f.write(md)
            print(f"  └ [{idx}/{len(urls)}] 처리 완료: {url}")
            time.sleep(0.2 if config["mode"] == "static" else 0.4)  # 동적 모드에서는 페이지 로딩 시간 고려

    if browser: browser.close()
    if playwright_ctx: playwright_ctx.stop()


if __name__ == "__main__":
    run_crawler("cloud")
    run_crawler("lottewellfood")