"""網站健康檢查：任何一項不符就 exit 1，讓 GitHub 顯示紅色叉叉並寄信通知。"""
import json, os, random, re, sys, time
import requests

URL = os.environ.get('SITE_URL', 'https://kabi-garage.61064227y.workers.dev')
MIN_CARS = 500            # 低於這個台數視為異常（目前約 816 台）
problems = []

def get(url):
    err = None
    for i in range(3):
        try:
            r = requests.get(url, timeout=30)
            r.raise_for_status(); r.encoding = 'utf-8'; return r
        except requests.RequestException as e:
            err = e; time.sleep(5 * (i + 1))
    raise err

try:
    html = get(URL).text
except requests.RequestException as e:
    print(f'❌ 網站打不開：{e}'); sys.exit(1)

def need(ok, msg):
    print(('✅ ' if ok else '❌ ') + msg)
    if not ok: problems.append(msg)

need('<title>卡比車庫｜線上車庫</title>' in html, '網頁標題正確')
need('https://lin.ee/wqDqQ1U' in html, '頁首 LINE 連結正確')
need('@390xutif' in html, '詳細頁 LINE 預填訊息使用官方帳號 @390xutif')
need('@motor178' not in html, '沒有出現門市 LINE 帳號 @motor178')
need('tel:' not in html and '撥打電話' not in html, '沒有電話連結或「撥打電話」')
need('<span class="logo-sub">線上車庫</span>' in html, '頁首副標為「線上車庫」')

m = re.search(r'var DATA = ', html)
cars = []
if m:
    try: cars, _ = json.JSONDecoder().raw_decode(html, m.end())
    except ValueError: pass
need(len(cars) >= MIN_CARS, f'車輛資料共 {len(cars)} 台（至少 {MIN_CARS}）')
if cars:
    bad_img = [c['num'] for c in cars if not c.get('img')]
    bad_url = [c['num'] for c in cars if not str(c.get('u', '')).startswith('https://shop.2motor.tw/')]
    no_desc = [c['num'] for c in cars if not c.get('d')]
    need(not bad_img, f'每台都有照片（缺：{bad_img[:5]}）')
    need(not bad_url, f'每台都有商城網址（缺：{bad_url[:5]}）')
    if no_desc: print(f'⚠ {len(no_desc)} 台沒有車況內文（僅提醒）：{no_desc[:5]}')
    snap = re.search(r'資料快照 ([\d/]+ [\d:]+)', html)
    print('ℹ 資料快照', snap[1] if snap else '找不到')

    if not os.environ.get('SKIP_IMG'):    # 抽 5 張照片確認商城圖片還打得開
        sample = [random.choice(c['img']) for c in random.sample(cars, 5)]
        fails = []
        for u in sample:
            try: requests.head(u, timeout=20, allow_redirects=True).raise_for_status()
            except requests.RequestException: fails.append(u)
        need(len(fails) < 3, f'抽查照片 {5 - len(fails)}/5 張可開啟')

if problems:
    print('\n⚠ 發現問題：\n- ' + '\n- '.join(problems)); sys.exit(1)
print('\n全部正常')
