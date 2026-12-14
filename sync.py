"""比對商城與 site/index.html 內的資料，有變動才改寫網頁。抓取異常一律中止，保留舊版。"""
import json, os, re, sys, time, datetime, zoneinfo
from urllib.parse import unquote
import requests
from bs4 import BeautifulSoup

BASE = 'https://shop.2motor.tw'
PAGE = 'site/index.html'
S = requests.Session()
S.headers['User-Agent'] = 'Mozilla/5.0 (kabi-garage sync)'

def get(url):
    for i in range(3):
        try:
            r = S.get(url, timeout=30); r.raise_for_status(); r.encoding = 'utf-8'
            time.sleep(0.5); return r.text
        except requests.RequestException:
            if i == 2: raise
            time.sleep(5 * (i + 1))

def handle(url):
    return unquote(url).split('?')[0].rstrip('/').split('/products/')[-1]

def price_of(text):
    found = re.findall(r'NT\$\s*([\d,]+)(?:\.\d+)?', text)
    return int(found[-1].replace(',', '')) if found else None  # 最後一個是特價

def parse_list(html):
    cards = {}
    for a in BeautifulSoup(html, 'html.parser').select('a[href*="/products/"]'):
        h = handle(a['href'])
        cards[h] = cards.get(h, '') + ' ' + a.get_text(' ', strip=True)
    out = {}
    end = r'\s*(?:Regular\s*price|NT\$|$)'
    for h, text in cards.items():
        t = (re.search(r'【([^】]+)】\s*(.*?)' + end, text) or
             re.search(r'([\u4e00-\u9fff]{2,6}店)[】\s]*((?:19|20)\d\d.*?)' + end, text))  # 店名少了【】
        if t and price_of(text):
            out[h] = {'s': t[1], 'title': t[2], 'p': price_of(text)}
        elif price_of(text):
            print('標題無法解析', h)
            out[h] = {'s': None, 'title': None, 'p': price_of(text)}  # 仍在架上，不可當成下架
    return out

def listing():
    all_cars = {}
    for n in range(1, 80):
        cars = parse_list(get(f'{BASE}/collections/all?limit=50&page={n}&sort=featured'))
        if not set(cars) - set(all_cars): return all_cars
        all_cars.update(cars)
    raise SystemExit('分頁超過上限')

def media_images(html):
    """讀商品頁內嵌 product JSON 的 media（依 position 排序，只取圖片）。"""
    dec = json.JSONDecoder()
    for m in re.finditer(r'"media"\s*:\s*(?=\[)', html):
        try: items, _ = dec.raw_decode(html, m.end())
        except ValueError: continue
        imgs = []
        for x in sorted((x for x in items if isinstance(x, dict)), key=lambda x: x.get('position') or 0):
            kind = str(x.get('type') or x.get('media_type') or '').lower()
            url = x.get('url') or x.get('src') or ''
            if 'image' in kind and url:
                imgs.append(('https:' + url if url.startswith('//') else url).split('?')[0])
        if imgs: return imgs
    return []

WARN = re.compile(r'(車架|車台|大樑)[^。，]{0,8}(燒焊|焊|校正|偏移|歪|變形|斷|裂|鏽蝕|板過|切除|問題)'
                  r'|(燒焊|焊接|校正)[^。，]{0,6}(車架|車台|大樑)|支架[^。，]{0,4}切除')

def warning(lines):
    for t in lines:
        if WARN.search(t):
            t = next((p for p in re.split('[◎◉。]', t) if WARN.search(p)), t)
            return t.strip('◉◎🔹 '), ('後排架支架切除' if '排架' in t else None)
    return None, None

def mileage(text):
    m = re.search(r'里程數?\s*[:：]?\s*約?\s*([\d,]+)([Xx]*)\s*(?:公里|KM|km)', text)
    if not m: return '', None
    num = m[1].replace(',', '')
    return f'約{num}{m[2]} 公里', int(num + '0' * len(m[2]))

def description(soup, html):
    meta = soup.find('meta', attrs={'name': 'description'})
    lines = [t.strip() for t in soup.get_text('\n').split('\n') if t.strip()]
    start = next((i for i, t in enumerate(lines) if '車款】' in t or t.startswith('詳細車況')), None)
    if start is None:
        start = next((i + 1 for i in range(len(lines) - 1, -1, -1) if lines[i] == '數量'), None)
    if start is None or start >= len(lines) or lines[start].startswith(('錯誤', '分享', '瀏覽更多')):
        return [x.strip() for x in re.split('[◎◉]', meta['content']) if x.strip()] if meta else []
    out = []
    for t in lines[start:]:
        if t.startswith(('錯誤', '分享', '瀏覽更多')): break
        # 網頁把同一句拆成多段時接回去
        if out and not t.startswith(('◎', '◉', '📌', '🔹', '【', '此車款')) and (
                t.startswith(('：', ':', '公里')) or out[-1].endswith(('約', '：', ':'))):
            out[-1] += t
        else:
            out.append(t)
    return out

def detail(url, card, old, known):
    html = get(url); soup = BeautifulSoup(html, 'html.parser')
    imgs = media_images(html)
    if not imgs: raise SystemExit(f'抓不到照片清單，中止：{url}')
    d = description(soup, html)
    title = card['title']
    y = re.match(r'\s*((?:19|20)\d\d)', title)
    num = re.search(r'#\s*(\w+)\s*$', title)
    name = re.sub(r'^\s*(?:19|20)\d\d\s*|\s*#\s*\w+\s*$', '', title).strip()
    same = old or next((v for v in known if v['n'] == name), None)
    brand = next((v['b'] for v in known if v['b'] in name), None)
    cat = same['c'] if same else ('電動車' if re.search('GOGORO|睿能|電動|EMOVING|IONEX', name, re.I)
                                  else '檔車' if re.search('檔|打檔|MSX|CBR|R15|MT-|GSX', name, re.I) else '速克達')
    m, mn = mileage(' '.join(d))
    car = {'n': name, 's': card['s'], 'y': int(y[1]) if y else 0, 'b': same['b'] if same else brand or '其他',
           'c': cat, 'p': card['p'], 'm': m, 'mn': mn,
           'g': '保固車款' if '保固車款' in html[:20000] + ' '.join(d[:3]) else '現況車款',
           'num': num[1] if num else '', 'img': imgs, 'd': d, 'u': url}
    if same and same.get('h'): car['h'] = same['h']
    # 警示掃整頁文字：有些車架註記不在車況列表裡
    meta = soup.find('meta', attrs={'name': 'description'})
    w, wl = warning(d + soup.get_text('\n').split('\n') + ([meta.get('content', '')] if meta else []))
    if not w and old: w, wl = old.get('w'), old.get('wl')  # 既有警示不自動移除
    if w:
        car['w'] = w
        if wl: car['wl'] = wl
    return car

def backfill(cars):
    """原本缺內文的車，回商品頁補抓；單台失敗只記錄，不中斷。"""
    todo = [v for v in cars if not v.get('d')]
    done = []
    for v in todo:
        try:
            soup = BeautifulSoup(html := get(f"{BASE}/collections/all/products/{handle(v['u'])}"), 'html.parser')
        except requests.RequestException as e:
            print('補內文失敗', v['num'], e); continue
        d = description(soup, html)
        if not d: continue
        v['d'] = d; done.append(v)
        w, wl = warning(d)
        if w and not v.get('w'):
            v['w'] = w
            if wl: v['wl'] = wl
            print('⚠ 請人工確認警示', v['num'], w)
    if todo: print(f'缺內文 {len(todo)} 台｜本次補上 {len(done)} 台')
    for v in done[:3]: print('範例', v['num'], v['d'][:6])
    return bool(done)

def output(changed):
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'], 'a') as f: f.write(f'changed={str(changed).lower()}\n')

def main():
    page = open(PAGE, encoding='utf-8').read()
    start = page.index('var DATA = ') + len('var DATA = ')
    data, end = json.JSONDecoder().raw_decode(page, start)
    # 頁首副標改為「線上車庫」
    head = '<span class="logo-sub">桃園中壢店</span>'
    renamed = head in page
    old = {handle(v['u']): v for v in data}
    new = listing()
    if len(new) < len(old) * 0.85:
        raise SystemExit(f'只抓到 {len(new)} 台（原 {len(old)} 台），疑似抓取異常，中止')
    added = [h for h in new if h not in old and new[h]['title']]
    removed = [h for h in old if h not in new]
    repriced = [h for h in new if h in old and new[h]['p'] != old[h]['p']]
    print(f'商城 {len(new)} 台｜新增 {len(added)}｜下架 {len(removed)}｜改價 {len(repriced)}')
    for label, hs in (('新增', added), ('下架', removed), ('改價', repriced)):
        for h in hs: print(label, h)
    filled = backfill([v for h, v in old.items() if h in new])
    if not (added or removed or repriced or filled):
        if renamed and '--dry-run' not in sys.argv:
            open(PAGE, 'w', encoding='utf-8').write(page.replace(head, head.replace('桃園中壢店', '線上車庫')))
            return output(True)
        return output(False)
    fresh = {h: detail(f'{BASE}/collections/all/products/{h}', new[h], old.get(h), data) for h in added}
    for h in repriced: old[h]['p'] = new[h]['p']
    result = list(fresh.values()) + [v for h, v in old.items() if h in new]
    for v in fresh.values():
        if v.get('w'): print('⚠ 請人工確認警示', v['num'], v['w'])
    if '--dry-run' in sys.argv:
        print(json.dumps(list(fresh.values())[:2], ensure_ascii=False, indent=1)); return output(False)
    blob = json.dumps(result, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')
    now = datetime.datetime.now(zoneinfo.ZoneInfo('Asia/Taipei')).strftime('%Y/%m/%d %H:%M')
    page = page[:start] + blob + page[end:]
    page = re.sub(r'資料快照 [\d/]+(?: \d\d:\d\d)?', f'資料快照 {now}', page)
    open(PAGE, 'w', encoding='utf-8').write(page.replace(head, head.replace('桃園中壢店', '線上車庫')))
    output(True)

if __name__ == '__main__': main()
