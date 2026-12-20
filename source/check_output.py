"""Check WTQ submission outputs before one-shot upload."""
import csv, json, sys
from pathlib import Path

def check(folder):
    root=Path(folder)
    for file,expected,columns in [('level1.csv',10,['bill_id','json']),('level2.csv',120,['bill_id','question_id','question','answer'])]:
        with open(root/file,encoding='utf-8-sig',newline='') as fh:
            reader=csv.DictReader(fh);rows=list(reader)
        assert reader.fieldnames==columns,(file,'wrong columns',reader.fieldnames)
        assert len(rows)==expected,(file,'wrong rows',len(rows),expected)
        for row in rows:
            assert all(str(row[k]).strip() for k in columns),(file,'empty value',row)
            if file=='level1.csv':
                obj=json.loads(row['json'])
                required=['provider','tariff','sanctioned_load_kw','bill_month','reading_date','issue_date','due_date','previous_reading','current_reading','units_consumed','charges','total_charges','taxes','total_taxes','current_bill','arrears','payable_within_due_date','payable_after_due_date']
                assert list(obj)==required,(row['bill_id'],'unexpected schema')
        print('PASS',file,len(rows),'rows')
    print('READY to inspect and submit')

if __name__=='__main__':
    try:check(sys.argv[1] if len(sys.argv)>1 else 'output')
    except Exception as exc:print('FAILED:',exc);sys.exit(1)
