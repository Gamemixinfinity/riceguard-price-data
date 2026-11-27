# -*- coding: utf-8 -*-
import argparse, csv, json, re
import unicodedata
from pathlib import Path
from datetime import date
import pymupdf as fitz

PROVINCES = 'กาญจนบุรี ฉะเชิงเทรา ชัยนาท นครนายก นนทบุรี นครปฐม ปทุมธานี เพชรบุรี ลพบุรี สิงห์บุรี สุพรรณบุรี ราชบุรี อยุธยา กำแพงเพชร พิจิตร นครสวรรค์ พิษณุโลก เพชรบูรณ์ อุตรดิตถ์ นครศรีธรรมราช บุรีรัมย์ นครราชสีมา ร้อยเอ็ด ขอนแก่น ยโสธร อุดรธานี อุบลราชธานี ศรีสะเกษ สุรินทร์ กรุงเทพ เชียงใหม่ พะเยา'.split()
PRICE = re.compile(r'(?<!\d)(\d{1,2},?\d{3})\s*[-–]\s*(\d{1,2},?\d{3})(?!\d)|(?<![\d/])(\d{1,2},\d{3}|\d{4,5})(?![\d/])')

def province_name(text):
    def norm(t):
        return ''.join(unicodedata.normalize('NFKC',t).split())
    return next((p for p in PROVINCES if norm(p)==norm(text)),None)

def _read_v4(path):
    rows=[]
    with fitz.open(path) as doc:
        if len(doc)==1:
            # Only skip a recognized wholesale-only report, never an unknown scan.
            text=doc[0].get_text()
            if 'ตลาดกรุงเทพ' in text and ('100ก.ก.' in text or '100 ก.ก.' in text):
                m=re.match(r'pricerice(\d{2})(\d{2})(\d{4})',Path(path).name,re.I)
                if m:
                    d,mo,y=map(int,m.groups())
                    return date(y-543 if y>=2400 else y,mo,d).isoformat(),[]
            raise ValueError('Unrecognized single-page report')
        header="\n".join(page.get_text() for page in doc)
        months='มกราคม กุมภาพันธ์ มีนาคม เมษายน พฤษภาคม มิถุนายน กรกฎาคม สิงหาคม กันยายน ตุลาคม พฤศจิกายน ธันวาคม'.split()
        header=header.replace('กุมภาพันธ ','กุมภาพันธ์ ').replace('สิงหาาคม','สิงหาคม')
        match=re.search(r'(\d{1,2})\s+('+'|'.join(months)+r')\s+(25\d\d)',header)
        if not match: raise ValueError('Report date not found')
        day,month,year=match.groups(); dt=date(int(year)-543,months.index(month)+1,int(day)).isoformat()
        for i,page in enumerate(doc):
            if i==0: continue # wholesale prices are not paddy prices
            if i>2: raise ValueError('Unexpected page layout')
            lines=[]
            for block in page.get_text('rawdict')['blocks']:
                for line in block.get('lines',[]):
                    chars=[ch for span in line['spans'] for ch in span['chars']]
                    while chars and chars[0]['c'].isspace(): chars.pop(0)
                    while chars and chars[-1]['c'].isspace(): chars.pop()
                    if not chars: continue
                    s=''.join(ch['c'] for ch in chars)
                    # Preserve character offsets for the price matches.
                    line['chars']=chars
                    x,y,x1,y1=line['bbox']; x=chars[0]['bbox'][0]
                    lines.append((x/page.rect.width,(y+y1)/2/page.rect.height,s,line))
            if i==1:
                anchors=[(x,y,province_name(t)) for x,y,t,l in lines if x<.36 and .22<y<.90 and province_name(t)]
                expected=set(PROVINCES[:20])
                actual={t for x,y,t in anchors}
                if actual not in (expected, expected|{'กรุงเทพ'}) or len(anchors)!=len(actual):
                    raise ValueError('Unexpected paddy provinces: '+str(actual))
                for x,y,province in anchors:
                    cells=[[],[]]
                    for xx,yy,t,l in lines:
                        if abs(yy-y)>.009 or xx<.36 or not t: continue
                        cells[int(xx>=.60)].append(t)
                    for condition,values in zip(['15%','25%'],cells):
                        add(rows,dt,path,i,province,'ข้าวเปลือกเจ้า',None,condition,' '.join(values),None)
            else:
                # Anchor each row by its province text; select price by its actual x position.
                seasons={}
                for x,y,s,l in lines:
                    if y<.20 and 'หอมมะลิ' in s:
                        m=re.search(r'\d{2}/\d{2}',s)
                        if m: seasons['left' if x<.47 else 'right']=m.group()
                if set(seasons)!= {'left','right'}: raise ValueError('Jasmine crop seasons not found')
                bulk='เหมาชื้น' if any(.52<y<.60 and x<.48 and 'เหมาชื้น' in s for x,y,s,l in lines) else '25%'
                anchors=[]
                for x,y,s,l in lines:
                    p=province_name(s.split('(')[0])
                    if not p: continue
                    if .24<y<.51:
                        side='left' if x<.47 else 'right'; kind='ข้าวเปลือกเจ้าหอมมะลิ'; season=seasons[side]; bounds=(.17,.32,.47) if side=='left' else (.62,.785,1); cond=['15%','25%' if side=='left' else 'ข้าวสด']
                    elif .60<y<.69:
                        if x<.48: kind='ข้าวเปลือกเหนียว (กข.6)'; bounds=(.18,.32,.48); cond=['15%',bulk]
                        else: kind='ข้าวเปลือกหอมปทุม'; bounds=(.58,.715,.90) if any(.56<yy<.60 and .71<xx<.76 and ('25%' in tt or 'ราคา' in tt) for xx,yy,tt,ll in lines) else (.62,.785,1); cond=['15%','25%']
                        m=re.search(r'\d{2}/\d{2}',s); season=m.group() if m else None
                    elif .77<y<.89:
                        if x<.53: kind='ข้าวเปลือกเหนียว'; bounds=(.21,.37,.53); cond=['15%','เหมาชื้น' if any(.73<yy<.77 and xx<.53 and 'เหมาชื้น' in tt for xx,yy,tt,ll in lines) else '25%']
                        else: kind='ข้าว กข 79'; bounds=(.70,.84,1); cond=['15%','25-30%']
                        season=None
                    else: continue
                    anchors.append((x,y,s,p,kind,season,bounds,cond))
                for x,y,s,p,kind,season,(a,b,c),conditions in anchors:
                    prices=[[],[]]; note=re.search(r'\(([^)]+)\)',s); note=note.group(1) if note else None
                    for xx,yy,t,l in lines:
                        if abs(yy-y)>.009 or xx<x-.03 or xx>=c: continue
                        t=re.sub(r'(?<=\d)\.(?=\d{3}(?!\d))',',',t)
                        for m in PRICE.finditer(t):
                            # For province and price sharing one text line, price belongs to first column.
                            pos=l['chars'][m.start()]['bbox'][0]/page.rect.width
                            if a-.008<=pos<c: prices[int(pos>=b)].append(m.group())
                        if kind=='ข้าวเปลือกเหนียว' and xx>=b and '69/70' in t: season='69/70'
                    for condition,values in zip(conditions,prices):
                        if len(values)>1: raise ValueError('Ambiguous price '+s+str(values))
                        add(rows,dt,path,i,p,kind,season,condition,values[0] if values else '',note)
        if len(doc)>1 and sum(r['page']==2 for r in rows)not in (40,42): raise ValueError('Expected 20 paddy rows')
    return dt,rows

def add(rows,dt,path,i,province,kind,season,condition,raw,note):
    raw=raw.strip(); original=raw; raw=re.sub(r'(?<=\d)\.(?=\d{3}(?!\d))',',',raw); m=PRICE.fullmatch(raw)
    if raw!=original: note=(note+'; ' if note else '')+'Normalized separator: '+original
    if m:
        low,high=(m[1],m[2]) if m[1] else (m[3],m[3]); low,high=int(low.replace(',','')),int(high.replace(',',''))
        if not 1000<=low<=50000 or not 1000<=high<=50000: raise ValueError('Invalid price '+raw)
        if low>high:
            note=(note+'; ' if note else '')+'Invalid source range: '+raw
            low=high=None
    elif raw in ('','-','–'): low=high=None
    else: raise ValueError('Unexpected price '+raw)
    rows.append(dict(date=dt,province={'อยุธยา':'พระนครศรีอยุธยา','กรุงเทพ':'กรุงเทพมหานคร'}.get(province,province),rice_type=kind,crop_year=season,condition=condition,min_price=low,max_price=high,mid_price=(low+high)/2 if low is not None else None,unit='THB/ton',note=note,source=path.name,page=i+1))

def _read_v3(path):
    rows=[]
    with fitz.open(path) as doc:
        header="\n".join(page.get_text() for page in doc)
        months='มกราคม กุมภาพันธ์ มีนาคม เมษายน พฤษภาคม มิถุนายน กรกฎาคม สิงหาคม กันยายน ตุลาคม พฤศจิกายน ธันวาคม'.split()
        match=re.search(r'(\d{1,2})\s+('+'|'.join(months)+r')\s+(25\d\d)',header)
        if not match: raise ValueError('Report date not found')
        day,month,year=match.groups(); dt=date(int(year)-543,months.index(month)+1,int(day)).isoformat()
        for i,page in enumerate(doc):
            if i==0: continue # wholesale prices are not paddy prices
            if i>2: raise ValueError('Unexpected page layout')
            lines=[]
            for block in page.get_text('dict')['blocks']:
                for line in block.get('lines',[]):
                    s=''.join(span['text'] for span in line['spans']).strip()
                    x,y,x1,y1=line['bbox']; lines.append((x/page.rect.width,(y+y1)/2/page.rect.height,s,line))
            if i==1:
                anchors=[(x,y,t) for x,y,t,l in lines if x<.36 and .22<y<.90 and t in PROVINCES]
                expected=set(PROVINCES[:20])
                actual={t for x,y,t in anchors}
                if actual not in (expected, expected|{'กรุงเทพ'}) or len(anchors)!=len(actual):
                    raise ValueError('Unexpected paddy provinces: '+str(actual))
                for x,y,province in anchors:
                    cells=[[],[]]
                    for xx,yy,t,l in lines:
                        if abs(yy-y)>.009 or xx<.36 or not t: continue
                        cells[int(xx>=.60)].append(t)
                    for condition,values in zip(['15%','25%'],cells):
                        add(rows,dt,path,i,province,'ข้าวเปลือกเจ้า',None,condition,' '.join(values),None)
            else:
                # Anchor each row by its province text; select price by its actual x position.
                seasons={}
                for x,y,s,l in lines:
                    if y<.20 and 'หอมมะลิ' in s:
                        m=re.search(r'\d{2}/\d{2}',s)
                        if m: seasons['left' if x<.47 else 'right']=m.group()
                if set(seasons)!= {'left','right'}: raise ValueError('Jasmine crop seasons not found')
                bulk='เหมาชื้น' if any(.52<y<.60 and x<.48 and 'เหมาชื้น' in s for x,y,s,l in lines) else '25%'
                anchors=[]
                for x,y,s,l in lines:
                    p=next((p for p in PROVINCES if s.startswith(p)),None)
                    if not p: continue
                    if .24<y<.51:
                        side='left' if x<.47 else 'right'; kind='ข้าวเปลือกเจ้าหอมมะลิ'; season=seasons[side]; bounds=(.17,.32,.47) if side=='left' else (.62,.785,1); cond=['15%','25%' if side=='left' else 'ข้าวสด']
                    elif .60<y<.69:
                        if x<.48: kind='ข้าวเปลือกเหนียว (กข.6)'; bounds=(.18,.32,.48); cond=['15%',bulk]
                        else: kind='ข้าวเปลือกหอมปทุม'; bounds=(.58,.715,.90) if any(.56<yy<.60 and .71<xx<.76 and '25%' in tt for xx,yy,tt,ll in lines) else (.62,.785,1); cond=['15%','25%']
                        m=re.search(r'\d{2}/\d{2}',s); season=m.group() if m else None
                    elif .77<y<.89:
                        if x<.53: kind='ข้าวเปลือกเหนียว'; bounds=(.21,.37,.53); cond=['15%','เหมาชื้น' if any(.73<yy<.77 and xx<.53 and 'เหมาชื้น' in tt for xx,yy,tt,ll in lines) else '25%']
                        else: kind='ข้าว กข 79'; bounds=(.70,.84,1); cond=['15%','25-30%']
                        season=None
                    else: continue
                    anchors.append((x,y,s,p,kind,season,bounds,cond))
                for x,y,s,p,kind,season,(a,b,c),conditions in anchors:
                    prices=[[],[]]; note=re.search(r'\(([^)]+)\)',s); note=note.group(1) if note else None
                    for xx,yy,t,l in lines:
                        if abs(yy-y)>.009 or xx<x-.03 or xx>=c: continue
                        t=re.sub(r'(?<=\d)\.(?=\d{3}(?!\d))',',',t)
                        for m in PRICE.finditer(t):
                            # For province and price sharing one text line, price belongs to first column.
                            pos=xx if not any(t.startswith(pp) for pp in PROVINCES) else a+.005
                            if a-.008<=pos<c: prices[int(pos>=b)].append(m.group())
                        if kind=='ข้าวเปลือกเหนียว' and xx>=b and '69/70' in t: season='69/70'
                    for condition,values in zip(conditions,prices):
                        if len(values)>1: raise ValueError('Ambiguous price '+s+str(values))
                        add(rows,dt,path,i,p,kind,season,condition,values[0] if values else '',note)
        if len(doc)>1 and sum(r['page']==2 for r in rows)not in (40,42): raise ValueError('Expected 20 paddy rows')
    return dt,rows


def read_pdf(path):
    path = Path(path)
    errors = []
    for label, reader in (("V4", _read_v4), ("V3 fallback", _read_v3)):
        try:
            dt, rows = reader(path)
            if rows and not any(r['min_price'] is not None for r in rows):
                raise ValueError('No usable prices in regional table')
            if not rows:
                with fitz.open(path) as doc:
                    if len(doc) != 1:
                        raise ValueError('Empty multi-page report')
            if label != "V4":
                print('[FALLBACK V3]', path.name, errors[0])
            return dt, rows
        except Exception as exc:
            errors.append(f'{label}: {type(exc).__name__}: {exc}')
    raise ValueError(' | '.join(errors))


def main():
    parser=argparse.ArgumentParser(); parser.add_argument('folder',nargs='?',default='.'); args=parser.parse_args(); folder=Path(args.folder); rows=[]
    for f in sorted(folder.glob('Pricerice*.pdf')):
        dt,items=read_pdf(f); rows.extend(items); valid=[r for r in items if r['min_price'] is not None]; print(dt, 'prices:',len(valid),'provinces:',len({r['province'] for r in valid}))
    if not rows: raise SystemExit('No regional prices found')
    rows.sort(key=lambda r:r['date']); (folder/'rice_prices.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
    with (folder/'rice_prices.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    print('Saved rice_prices.json and rice_prices.csv')
if __name__=='__main__': main()
