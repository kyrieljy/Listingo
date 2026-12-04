"""Fail-closed, per-site frozen holdout acceptance. Never enables sites."""
import argparse
from datetime import datetime,timezone,timedelta
import json
import math
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend.app.services.parser_sites import SITES,site_for,product_id

def aggregate(manifest,reports):
    reasons=[];site=manifest.get('site');cases=manifest.get('cases',[])
    if site not in SITES:reasons.append('未注册站点')
    expected_version=SITES[site].version if site in SITES else None
    ids=[c['id'] for c in cases];products=[product_id(c['url']) for c in cases]
    if len(ids)!=len(set(ids)) or len(products)!=len(set(products)) or None in products:reasons.append('商品或样本编号重复／无效')
    if any(site_for(c['url'])!=site for c in cases):reasons.append('清单混入其他站点')
    if not manifest.get('independent') or not manifest.get('audit_zero_overlap'):reasons.append('缺少独立样本零重合审计')
    if not manifest.get('frozen_at') or not manifest.get('implementation_sha256'):reasons.append('缺少冻结时间／实现指纹')
    fingerprints={r.get('implementation_sha256') for r in reports}
    if fingerprints!={manifest.get('implementation_sha256')}:reasons.append('实现指纹缺失或不一致')
    dates=set();seen_reports=set();rows=[];by_id={c['id']:[] for c in cases}
    linux=bool(reports)
    for report in reports:
        stamp=report.get('created_at','')
        if stamp in seen_reports:reasons.append('重复轮次报告');continue
        seen_reports.add(stamp)
        try:
            instant=datetime.fromisoformat(stamp)
            dates.add(instant.astimezone(timezone(timedelta(hours=8))).date().isoformat())
            if instant<datetime.fromisoformat(manifest['frozen_at']):reasons.append('报告早于冻结时间')
        except (ValueError,KeyError,TypeError):reasons.append('无效冻结或报告时间')
        if report.get('cache_enabled') is not False:reasons.append('真实联网报告命中缓存策略')
        if report.get('kind')!='real-network-production-importer':reasons.append('报告不是实际导入器联网报告')
        linux &= report.get('os')=='Linux' and report.get('browser_channel')=='bundled-chromium'
        present=set()
        for row in report.get('cases',[]):
            ident=row.get('id')
            if ident not in by_id or ident in present:reasons.append('报告样本不匹配或重复');continue
            present.add(ident);rows.append(row);by_id[ident].append(row)
            original=next(c for c in cases if c['id']==ident)
            if row.get('url')!=original['url'] or row.get('site')!=site or row.get('adapter_version')!=expected_version:reasons.append('测试链接／站点／版本不一致')
        if present!=set(ids):reasons.append('轮次缺少冻结样本')
    reviewed=all(c.get('human_reviewed') and c.get('reviewed_by') and c.get('expected_identities') for c in cases) and bool(cases)
    categories=len({c.get('category') for c in cases if c.get('category')})
    available=sum(r.get('status') in {'succeeded','partial_failed','failed'} and r.get('image_count',0)>0 for r in rows)
    complete=sum(r.get('status')=='succeeded' and r.get('image_count',0)>0 for r in rows)
    matched=total_expected=total_actual=wrong=0;durations=[]
    for case in cases:
        expected=set(case.get('expected_identities',[]))
        for row in by_id[case['id']]:
            actual={i['identity'] for i in row.get('parser_metadata',{}).get('images',[])}
            matched+=len(expected&actual);total_expected+=len(expected);total_actual+=len(actual);wrong+=len(actual-expected)
            if row.get('processing_seconds') is None:reasons.append('缺少有效处理耗时')
            else:durations.append(row['processing_seconds']*1000)
    precision=matched/total_actual if total_actual else 0;recall=matched/total_expected if total_expected else 0
    p95=sorted(durations)[max(0,math.ceil(len(durations)*.95)-1)] if durations else None
    coverage=bool(cases) and len(reports)>=3 and all(len(v)>=3 for v in by_id.values()) and len(dates)>=2
    if len(cases)<30 or categories<5:reasons.append('不足30商品／5类')
    if not reviewed:reasons.append('缺少逐图人工标注')
    if len(rows)<90 or not coverage:reasons.append('不足三轮／90次／跨两日完整覆盖')
    if not linux:reasons.append('缺少Linux／捆绑Chromium证据')
    if not rows or available/len(rows)<.95:reasons.append('全输入可用率不足95%')
    if precision<.99 or recall!=1 or wrong:reasons.append('准确率／召回／零混图未达标')
    if p95 is None or p95>60000:reasons.append('处理P95未达标')
    return dict(site=site,adapter_version=expected_version,status='未验收' if reasons else '已验收',reasons=sorted(set(reasons)),sample_count=len(cases),categories=categories,runs=len(rows),available=available,complete=complete,partial=sum(r.get('status')=='partial_failed' for r in rows),failed=sum(r.get('status')=='failed' for r in rows),available_rate=available/len(rows) if rows else None,precision=precision,recall=recall,wrong_images=wrong,p95_ms=p95,dates=sorted(dates),linux_chromium=linux,automatic_opening_performed=False)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest',type=Path,required=True);parser.add_argument('--reports',type=Path,nargs='*',default=[]);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();result=aggregate(json.loads(args.manifest.read_text(encoding='utf-8-sig')),[json.loads(p.read_text(encoding='utf-8-sig')) for p in args.reports])
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(str(args.output.resolve()));return 0 if result['status']=='已验收' else 2
if __name__=='__main__':raise SystemExit(main())
