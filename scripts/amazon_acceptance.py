"""Aggregate real Amazon gallery runs; incomplete evidence never passes acceptance."""
import argparse
from datetime import datetime, timezone, timedelta
import json
import math
from pathlib import Path
import platform


def aggregate(manifest,reports,golden=None):
    reviewed={case['id']:case for case in manifest if case.get('human_reviewed') and case.get('expected_identities')}
    reports=list({r['created_at']:r for r in reports}.values())
    known={case['id'] for case in manifest}
    eligible=[case for report in reports for case in report['cases'] if case['id'] in known]
    success=sum(case.get('status')=='succeeded' and case.get('image_count',0)>0 for case in eligible)
    durations=sorted(case.get('elapsed_seconds',150)*1000 for case in eligible)
    p95=durations[max(0,math.ceil(len(durations)*.95)-1)] if durations else 0
    matched=expected_count=actual_count=wrong=labelled_runs=0
    for case in eligible:
        oracle=reviewed.get(case['id'])
        if not oracle:continue
        expected=set(oracle['expected_identities'])
        actual={image['identity'] for image in case.get('parser_metadata',{}).get('images',[])}
        matched+=len(expected&actual);expected_count+=len(expected);actual_count+=len(actual);wrong+=len(actual-expected);labelled_runs+=1
    precision=matched/actual_count if actual_count else 0
    recall=matched/expected_count if expected_count else 0
    dates={datetime.fromisoformat(report['created_at']).astimezone(timezone(timedelta(hours=8))).date().isoformat() for report in reports}
    linux=all(report.get('os')=='Linux' and report.get('browser_channel')=='bundled-chromium' for report in reports) and bool(reports)
    golden_ids=set(golden.get('passed_ids',[])) if golden and golden.get('source_kind')=='real-reviewed-golden' and golden.get('adapter_version')=='amazon-us-v1' else set()
    result=dict(adapter_version='amazon-us-v1',sample_count=len(reviewed),categories=len({c.get('category') for c in reviewed.values() if c.get('category')}),golden_total=len(reviewed),golden_passed=len(golden_ids & set(reviewed)),runs=len(eligible),successful_runs=success,dates=sorted(dates),precision=precision,gallery_recall=recall,wrong_product_images=wrong,p95_ms=round(p95,2),human_reviewed=bool(eligible) and labelled_runs==len(eligible))
    reasons=[]
    if len(reviewed)<30:reasons.append('不足30个经过人工复核的真实商品样本')
    if result['categories']<5:reasons.append('不足5个真实商品类别')
    if len(eligible)<90:reasons.append('不足90次真实联网测试')
    if len(dates)<2:reasons.append('未跨两个上海时区日期运行')
    if not linux:reasons.append('尚无完整的Linux/捆绑Chromium环境验证')
    if not result['human_reviewed']:reasons.append('存在未标注或未复核的测试结果')
    if not eligible or success/len(eligible)<.95:reasons.append('完整解析可用率未达95%')
    if precision<.99 or recall<1 or wrong:reasons.append('图库准确率、召回率或跨商品排除未达标')
    if p95>60000:reasons.append('P95超过60秒')
    if result['golden_total']<30 or result['golden_passed']!=result['golden_total']:reasons.append('真实标注固定样本回归未全部通过或缺少结果文件')
    coverage=bool(reviewed)
    for ident in reviewed:
        count=sum(case['id']==ident for case in eligible)
        run_dates={datetime.fromisoformat(r['created_at']).astimezone(timezone(timedelta(hours=8))).date() for r in reports if any(c['id']==ident for c in r['cases'])}
        if count<3 or len(run_dates)<2:
            coverage=False
            reasons.append('存在未完成至少3轮且跨两日的标注商品');break
    result.update(linux_chromium=linux,all_samples_three_runs_two_dates=coverage)
    return dict(status='已验收' if not reasons else '未验收',reasons=reasons,quality_upload=result,counts=dict(labelled_runs=labelled_runs,total_runs=len(eligible)),linux_chromium=linux)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest',type=Path,required=True);parser.add_argument('--reports',type=Path,nargs='+',required=True);parser.add_argument('--output',type=Path,required=True);parser.add_argument('--golden-report',type=Path)
    args=parser.parse_args();result=aggregate(json.loads(args.manifest.read_text(encoding='utf-8-sig')),[json.loads(p.read_text(encoding='utf-8-sig')) for p in args.reports],json.loads(args.golden_report.read_text(encoding='utf-8-sig')) if args.golden_report else None)
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(str(args.output.resolve()))
    return 0 if result['status']=='已验收' else 2


if __name__=='__main__':raise SystemExit(main())
