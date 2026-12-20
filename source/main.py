#!/usr/bin/env python3
"""WTQ Utility Bill Decoder. Allowed Gemini Flash-Lite vision model only."""
import argparse, base64, csv, json, logging, mimetypes, os, re, sys, time, urllib.error, urllib.request
from pathlib import Path

FIELDS = ['provider','tariff','sanctioned_load_kw','bill_month','reading_date','issue_date','due_date','previous_reading','current_reading','units_consumed','charges','total_charges','taxes','total_taxes','current_bill','arrears','payable_within_due_date','payable_after_due_date']
CHARGES = {'energy','fixed','fpa','quarterly_adjustment','surcharge','meter_rent','subsidy','other'}
TAXES = {'gst','electricity_duty','income_tax','municipal_tax','other_tax'}
EXTRACTION_INSTRUCTION = '''You are an extremely precise Pakistani electricity-bill image reader. Read ALL of the attached original bill including its small-print charge table and history. NEVER infer obscured or missing values. Extract exactly one JSON object with keys:
provider (KE, LESCO, IESCO), tariff, sanctioned_load_kw, bill_month (YYYY-MM), reading_date, issue_date, due_date (YYYY-MM-DD), previous_reading, current_reading, units_consumed, charges (array of {"type": ..., "amount": number}), total_charges, taxes (array of {"type":..., "amount":number}), total_taxes, current_bill, arrears, payable_within_due_date, payable_after_due_date.
Exact charge types: energy, fixed, fpa, quarterly_adjustment, surcharge, meter_rent, subsidy, other. Tax types: gst, electricity_duty, income_tax, municipal_tax, other_tax.
RULES: Extract PRINTED numbers, do not recalculate or round. Remove Rs and commas. Never include name, CNIC, address, consumer/reference/meter/account number. Credit/CR/subsidy -> negative amount. If missing, covered, blank or unreadable use JSON null; empty charge/tax lists -> []. Charges/taxes should have ONE entry per nonzero printed charge/tax line, including repeated types; classify by printed SECTION not just wording. FPA/FCA -> fpa; QTA -> quarterly_adjustment; GST on FPA -> gst; municipal tax under taxes -> municipal_tax. Total charges and taxes are only PRINTED subtotals, otherwise null. Due date is date before surcharge, payable after due date highest amount if multiple shown. Output only JSON, no markdown. Bill filename: {filename}.'''
ANSWER_INSTRUCTION = '''You answer electricity bill questions. The attached image is the source of truth; structured extraction below is a convenient aid but might omit history tables. Use ONLY the bill image and its explicit values. No outside tariff information. Answer in ENGLISH. Never include personal identifiers. For calculations (percentages, differences, averages, ratios, estimations) compute carefully and show numeric support, label estimates and methodology. If insufficient data, say what is missing. If ambiguous, explain interpretation. Answer every question individually, precisely and concisely. Return ONLY JSON as {"answers": [{"question_id": "Q1", "answer": "..."}, ...]} with each asked question_id exactly once. The bill JSON is:\n{bill_json}\nQuestions:\n{questions_json}'''

def env_load(path):
    p=Path(path)
    if not p.exists(): return
    for line in p.read_text(encoding='utf-8').splitlines():
        line=line.strip()
        if not line or line.startswith('#') or '=' not in line: continue
        key,val=line.split('=',1)
        if key.strip() not in os.environ: os.environ[key.strip()]=val.strip().strip('"').strip("'")

def clean_json(text):
    text=re.sub(r'^```(?:json)?\s*|\s*```$', '', text.strip(), flags=re.I)
    try:return json.loads(text)
    except json.JSONDecodeError:
        a=text.find('{'); b=text.rfind('}')
        if a<0 or b<a: raise
        return json.loads(text[a:b+1])

def ask_gemini(image_path, prompt, max_tokens=9000):
    api_key=os.environ.get('API_KEY') or os.environ.get('GEMINI_API_KEY')
    if not api_key or api_key.startswith('your-'): raise RuntimeError('Set API_KEY in source/.env (never commit this key).')
    model=os.environ.get('MODEL_NAME','gemini-3.1-flash-lite')
    if model not in ('gemini-3.5-flash-lite','gemini-3.1-flash-lite'):
        raise ValueError('MODEL_NAME must be a Gemini model explicitly allowed in the WTQ guide')
    mime=mimetypes.guess_type(str(image_path))[0] or 'image/png'
    encoded=base64.b64encode(Path(image_path).read_bytes()).decode('ascii')
    payload={'contents':[{'parts':[{'text':prompt},{'inline_data':{'mime_type':mime,'data':encoded}}]}], 'generationConfig': {'responseMimeType':'application/json','temperature':0,'maxOutputTokens':max_tokens}}
    url=f'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent'
    raw=json.dumps(payload).encode('utf-8')
    for attempt in range(6):
        req=urllib.request.Request(url, data=raw, method='POST', headers={'x-goog-api-key':api_key,'Content-Type':'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=110) as resp: result=json.load(resp)
            text=''.join(p.get('text','') for candidate in result.get('candidates',[]) for p in candidate.get('content',{}).get('parts',[]))
            if not text: raise RuntimeError('Empty Gemini response: '+str(result)[:600])
            return clean_json(text)
        except urllib.error.HTTPError as exc:
            details=exc.read().decode('utf-8','replace')[:500]
            if exc.code not in (429,500,502,503,504) or attempt==5: raise RuntimeError(f'Gemini HTTP {exc.code}: {details}') from exc
            pause=min(40,4*2**attempt)
            logging.warning('Gemini busy (%s). Retry after %ss',exc.code,pause);time.sleep(pause)
        except (TimeoutError,urllib.error.URLError) as exc:
            if attempt==5:raise
            time.sleep(min(30,4*2**attempt))

def as_number(v):
    if v is None or v=='':return None
    if isinstance(v,(int,float)) and not isinstance(v,bool):return v
    s=str(v).upper().replace(',','').replace('RS.','').replace('PKR','').strip()
    neg='CR' in s or s.startswith('(') or s.startswith('-')
    s=re.sub(r'[^\d.]','',s)
    if not s:return None
    n=float(s)
    return -abs(n) if neg else n

def validate(data, filename):
    if not isinstance(data,dict):raise ValueError('Extraction should be JSON object')
    output={k:data.get(k) for k in FIELDS}
    prefix=filename.split('_')[0]
    expected={'KESC':'KE','LESCO':'LESCO','IESCO':'IESCO'}.get(prefix)
    if expected and output['provider']!=expected:
        logging.warning('Provider corrected from %r to filename provider %r',output['provider'],expected)
        output['provider']=expected
    for name in ['sanctioned_load_kw','previous_reading','current_reading','units_consumed','total_charges','total_taxes','current_bill','arrears','payable_within_due_date','payable_after_due_date']:
        output[name]=as_number(output[name])
    for name,allowed in [('charges',CHARGES),('taxes',TAXES)]:
        arr=[]
        for item in output[name] or []:
            if not isinstance(item,dict):continue
            t=str(item.get('type','other' if name=='charges' else 'other_tax')).lower().strip()
            if t not in allowed:t='other' if name=='charges' else 'other_tax'
            n=as_number(item.get('amount'))
            if n is not None and n != 0: arr.append({'type':t,'amount':n})
        output[name]=arr
    for key,pattern in [('bill_month',r'\d{4}-\d{2}'),('reading_date',r'\d{4}-\d{2}-\d{2}'),('issue_date',r'\d{4}-\d{2}-\d{2}'),('due_date',r'\d{4}-\d{2}-\d{2}')]:
        if output[key] is not None and not re.fullmatch(pattern,str(output[key])):
            logging.warning('%s has invalid date: %r; set to null',key,output[key]);output[key]=None
    return output

def read_csv(path,required):
    with open(path,newline='',encoding='utf-8-sig') as f:
        r=csv.DictReader(f)
        if not set(required).issubset(r.fieldnames or []):raise ValueError(f'{path}: Missing columns {set(required)-set(r.fieldnames or [])}')
        return list(r)

def write_csv(path, columns, rows):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path,'w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=columns,extrasaction='ignore');w.writeheader();w.writerows(rows)

def locate_bill(folder,id):
    for ext in ('.png','.jpg','.jpeg','.PNG','.JPG','.JPEG'):
        p=folder/(id+ext)
        if p.is_file():return p
    raise FileNotFoundError(f'Bill {id} missing in {folder}')

def main():
    p=argparse.ArgumentParser(description='WTQ AI Electricity Bill Decoder')
    p.add_argument('--bills',required=True,help='Folder of JPG/PNG bills')
    p.add_argument('--level1-template',help='Provided test/csv/level1.csv')
    p.add_argument('--level2-template',help='Provided test/csv/level2.csv')
    p.add_argument('--out',default='output',help='Output CSV folder')
    p.add_argument('--cache',default='.cache',help='Local rerun cache (not for submission)')
    p.add_argument('--extract-only',action='store_true',help='Inspect training bills before test templates arrive')
    args=p.parse_args()
    logging.basicConfig(level=logging.INFO,format='%(levelname)s %(message)s')
    env_load(Path(__file__).with_name('.env'))
    bills=Path(args.bills);out=Path(args.out);cache=Path(args.cache);cache.mkdir(parents=True,exist_ok=True)
    if args.level1_template:
        l1=read_csv(args.level1_template,['bill_id','json'])
    else:
        if not args.extract_only: p.error('Provide both CSV templates for final test mode')
        l1=[{'bill_id':x.stem,'json':''} for x in sorted(bills.iterdir()) if x.suffix.lower() in ('.jpg','.jpeg','.png')]
    if not args.extract_only and not args.level2_template:p.error('Required --level2-template')
    l2=read_csv(args.level2_template,['bill_id','question_id','question','answer']) if args.level2_template else []
    grouped={}
    for row in l2:grouped.setdefault(row['bill_id'],[]).append(row)
    bill_ids={row['bill_id'] for row in l1}
    if any(row['bill_id'] not in bill_ids for row in l2):raise ValueError('Level2 template contains unknown bill ID')
    for i,row in enumerate(l1,1):
        bid=row['bill_id'];img=locate_bill(bills,bid)
        logging.info('[%s/%s] Extract %s',i,len(l1),img.name)
        cachefile=cache/(bid+'_extract.json')
        if cachefile.exists(): extracted=json.loads(cachefile.read_text(encoding='utf-8'))
        else:
            extracted=validate(ask_gemini(img,EXTRACTION_INSTRUCTION.format(filename=img.name)),bid)
            cachefile.write_text(json.dumps(extracted,indent=2),encoding='utf-8')
        row['json']=json.dumps(extracted,separators=(',',':'),ensure_ascii=False)
        qs=grouped.get(bid,[])
        if qs:
            answerfile=cache/(bid+'_answers.json')
            if answerfile.exists(): answers=json.loads(answerfile.read_text(encoding='utf-8'))
            else:
                allans={}
                # Groups of 4 keep the generation focused and within output token limits.
                for start in range(0,len(qs),4):
                    batch=qs[start:start+4]
                    question_json=[{'question_id':r['question_id'],'question':r['question']} for r in batch]
                    prompt=ANSWER_INSTRUCTION.format(bill_json=json.dumps(extracted),questions_json=json.dumps(question_json,ensure_ascii=False))
                    raw=ask_gemini(img,prompt,max_tokens=3500)
                    for a in raw.get('answers',[]):
                        if isinstance(a,dict) and a.get('question_id') is not None:
                            allans[str(a['question_id'])]=str(a.get('answer') or '').strip()
                answers=allans
                answerfile.write_text(json.dumps(answers,indent=2,ensure_ascii=False),encoding='utf-8')
            for q in qs:
                answer=answers.get(q['question_id'],'')
                if not answer: raise RuntimeError(f'Missing answer for {bid} {q["question_id"]}: rerun after clearing answer cache')
                q['answer']=answer
        # Save valid checkpoint files after every bill to avoid losing work.
        write_csv(out/'level1.csv',['bill_id','json'],l1)
        if l2:write_csv(out/'level2.csv',['bill_id','question_id','question','answer'],l2)
    logging.info('SUCCESS: wrote %s (%s bills)',out/'level1.csv',len(l1))
    if l2:logging.info('SUCCESS: wrote %s (%s answers)',out/'level2.csv',len(l2))

if __name__=='__main__':
    try:main()
    except Exception as e:logging.error('%s',e);sys.exit(1)
