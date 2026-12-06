"""하천정보관리시스템 하천기본계획 도면 다운로더

평면도와 횡단면도 도면 DXF와 메타데이터를 다운로드한다.
"""

import argparse
import json
import os
import urllib.parse
import urllib.request

import wcwidth

BASE = "https://www.river.go.kr"
USER_AGENT = "Mozilla/5.0 (compatible; rimgis-downloader)"

DRAWING_GROUPS = {
    "DRAW0001": ("평면도", "plan"),
    "DRAW0003": ("횡단면도", "cross"),
}


# HTTP

def _request(path, data, method="POST"):
    encoded = urllib.parse.urlencode(data)
    headers = {"User-Agent": USER_AGENT}
    if method == "GET":
        url = BASE + path + "?" + encoded
        body = None
    else:
        url = BASE + path
        body = encoded.encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded; charset=UTF-8"
    return urllib.request.Request(url, data=body, method=method, headers=headers)

def _json(path, data, method="POST"):
    with urllib.request.urlopen(_request(path, data, method), timeout=60) as r:
        result = json.load(r)
    if result.get("status") != "success":
        raise RuntimeError(f"{path}: {result.get('errorMessage') or result}")
    return result

def _download(request, dest):
    tmp = dest + ".part"
    with urllib.request.urlopen(request, timeout=120) as r, open(tmp, "wb") as f:
        total = int(r.headers.get("Content-Length"))
        done = 0
        while chunk := r.read(1 << 20):
            f.write(chunk)
            done += len(chunk)
    if total and done != total:
        raise OSError(f"short read: {done} of {total} bytes")
    os.replace(tmp, dest)
    return done


# API

def search(name):
    rows = []
    page = 1
    while True:
        result = _json("/basicPlan/selectBasicPlanListNew.do", {
            "riverName": name, "page": page,
        }, method="GET")
        rows += result["rows"]
        if page == int(result["total"]):
            return rows
        page += 1

def info(code):
    for p in _json("/basicPlan/selectBasicPlanInfoList.do", {"rmpCode": code})["data"]:
        if p.get("rmpCode") == code:
            return p

def count_drawings(code, file_cls):
    return int(_json("/basicPlan/selectBasicPlanDrawingFileList.do", {
        "rmpcd": code, "fileCls": file_cls, "draw": 1,
        "start": 0, "length": 1})["recordsTotal"])

def get_drawings(code, file_cls):
    rows = []
    start = 0
    page_size = 100
    while True:
        result = _json("/basicPlan/selectBasicPlanDrawingFileList.do", {
            "rmpcd": code, "fileCls": file_cls, "draw": 1,
            "start": start, "length": page_size})
        rows += result["data"]
        start += page_size
        if start >= int(result["recordsTotal"]):
            return rows

def download_drawing(code, filename, dest):
    return _download(_request("/basicPlan/downloadBasicPlanDrawingFile.do",
                              {"rmpcd": code, "fileNm": filename}), dest)


# CLI

def cmd_search(args):
    rows = search(args.name)
    print(f"{args.name}: 총 {len(rows)}건")
    for r in rows:
        print(f"{r['rmpCode']} {r['planYear']} {float(r['rmpLen']):6.2f} km {r['pjtName']}")

def cmd_info(args):
    p = info(args.code)
    print(f"{args.code} {p['rmpYear']} {p['pjtName']}")
    for file_cls, (name, dirname) in sorted(DRAWING_GROUPS.items()):
        n = count_drawings(args.code, file_cls)
        print(f"{wcwidth.ljust(name, 8)} {n:3}건")

def cmd_download(args):
    code = args.code
    root = os.path.join("cache", code)
    manifest = {"plan": info(code), "drawings": {}}

    jobs = []
    for file_cls, (name, dirname) in sorted(DRAWING_GROUPS.items()):
        rows = get_drawings(code, file_cls)
        manifest["drawings"][dirname] = rows
        os.makedirs(os.path.join(root, dirname), exist_ok=True)
        jobs += [(row["fileNm"], os.path.join(root, dirname, row["fileNm"])) for row in rows]

    with open(os.path.join(root, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False)

    fetched = 0
    skipped = 0
    for i, (filename, dest) in enumerate(jobs, 1):
        if os.path.exists(dest):
            skipped += 1
            continue
        n = download_drawing(code, filename, dest)
        fetched += 1
        print(f"[{i:3}/{len(jobs):3}] {filename} {n / 1e6:4.1f} MB")
    print(f"done: {fetched} fetched, {skipped} already present, in {root}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    subparsers = parser.add_subparsers(dest="cmd", required=True)

    parser_search = subparsers.add_parser("search", help="하천기본계획 검색")
    parser_search.add_argument("name", help="하천명 (예: 한강, 낙동강)")
    parser_search.set_defaults(func=cmd_search)

    parser_info = subparsers.add_parser("info", help="하천기본계획 정보")
    parser_info.add_argument("code")
    parser_info.set_defaults(func=cmd_info)

    parser_download = subparsers.add_parser("download", help="하천기본계획 도면 다운로드")
    parser_download.add_argument("code")
    parser_download.set_defaults(func=cmd_download)

    args = parser.parse_args()
    args.func(args)

if __name__ == "__main__":
    main()
