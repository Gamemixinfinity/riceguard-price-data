# -*- coding: utf-8 -*-
import argparse, csv, json, re
from pathlib import Path
from datetime import date
import fitz

PROVINCES = 'กาญจนบุรี ฉะเชิงเทรา ชัยนาท นครนายก นนทบุรี นครปฐม ปทุมธานี เพชรบุรี ลพบุรี สิงห์บุรี สุพรรณบุรี ราชบุรี อยุธยา กำแพงเพชร พิจิตร นครสวรรค์ พิษณุโลก เพชรบูรณ์ อุตรดิตถ์ นครศรีธรรมราช บุรีรัมย์ นครราชสีมา ร้อยเอ็ด ขอนแก่น ยโสธร อุดรธานี อุบลราชธานี ศรีสะเกษ สุรินทร์ กรุงเทพ เชียงใหม่ พะเยา'.split()
PRICE = re.compile(r'(?<!\d)(\d{1,2},?\d{3})\s*[-–]\s*(\d{1,2},?\d{3})(?!\d)|(?<![\d/])(\d{1,2},\d{3}|\d{4,5})(?![\d/])')

def read_pdf(path):
    rows=[]
    with fitz.open(path) as doc:
        header=doc[0].get_text()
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
                for block in page.get_text('blocks'):
                    if block[6]!=0: continue
                    parts=block[4].strip().splitlines()
                    if not parts or parts[0].strip() not in PROVINCES: continue
                    if len(parts)!=3: raise ValueError('Unexpected paddy row '+repr(parts))
                    for condition,raw in zip(['15%','25%'],parts[1:]):
                        add(rows,dt,path,i,parts[0].strip(),'ข้าวเปลือกเจ้า',None,condition,raw,None)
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
                        else: kind='ข้าวเปลือกหอมปทุม'; bounds=(.62,.785,1); cond=['15%','25%']
                        m=re.search(r'\d{2}/\d{2}',s); season=m.group() if m else None
                    elif .77<y<.89:
                        if x<.53: kind='ข้าวเปลือกเหนียว'; bounds=(.21,.37,.53); cond=['15%','เหมาชื้น']
                        else: kind='ข้าว กข 79'; bounds=(.70,.84,1); cond=['15%','25-30%']
                        season=None
                    else: continue
                    anchors.append((x,y,s,p,kind,season,bounds,cond))
                for x,y,s,p,kind,season,(a,b,c),conditions in anchors:
                    prices=[[],[]]; note=re.search(r'\(([^)]+)\)',s); note=note.group(1) if note else None
                    for xx,yy,t,l in lines:
                        if abs(yy-y)>.009 or xx<x-.03 or xx>=c: continue
                        for m in PRICE.finditer(t):
                            # For province and price sharing one text line, price belongs to first column.
                            pos=xx if not any(t.startswith(pp) for pp in PROVINCES) else a+.005
                            if a-.008<=pos<c: prices[int(pos>=b)].append(m.group())
                        if kind=='ข้าวเปลือกเหนียว' and xx>=b and '69/70' in t: season='69/70'
                    for condition,values in zip(conditions,prices):
                        if len(values)>1: raise ValueError('Ambiguous price '+s+str(values))
                        add(rows,dt,path,i,p,kind,season,condition,values[0] if values else '',note)
        if len(doc)>1 and sum(r['page']==2 for r in rows)!=40: raise ValueError('Expected 20 paddy rows')
    return dt,rows

def add(rows,dt,path,i,province,kind,season,condition,raw,note):
    raw=raw.strip(); m=PRICE.fullmatch(raw)
    if m:
        low,high=(m[1],m[2]) if m[1] else (m[3],m[3]); low,high=int(low.replace(',','')),int(high.replace(',',''))
        if not 1000<=low<=high<=50000: raise ValueError('Invalid price '+raw)
    elif raw in ('','-','–'): low=high=None
    else: raise ValueError('Unexpected price '+raw)
    rows.append(dict(date=dt,province={'อยุธยา':'พระนครศรีอยุธยา','กรุงเทพ':'กรุงเทพมหานคร'}.get(province,province),rice_type=kind,crop_year=season,condition=condition,min_price=low,max_price=high,mid_price=(low+high)/2 if low is not None else None,unit='THB/ton',note=note,source=path.name,page=i+1))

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
