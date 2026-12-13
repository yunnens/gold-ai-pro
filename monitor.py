import os,json,math,hashlib,urllib.error,urllib.request,urllib.parse
from pathlib import Path
from datetime import datetime,timezone,timedelta
from zoneinfo import ZoneInfo
MYT=timezone(timedelta(hours=8)); UTC=timezone.utc
FRED=os.getenv('FRED_API_KEY',''); TWELVE=os.getenv('TWELVE_DATA_API_KEY',''); NEWS=os.getenv('NEWS_API_KEY','')
LEVELS=[4350,4380,4403,4450,4500]
def now(): return datetime.now(UTC)
def dt(s):
 t=datetime.fromisoformat(s.replace('Z','+00:00')); return t if t.tzinfo else t.replace(tzinfo=UTC)
def session(t):
 t=t.astimezone(ZoneInfo('America/New_York')); return t.weekday()<5 and 570<=t.hour*60+t.minute<960
def fetch(url,p):
 with urllib.request.urlopen(url+'?'+urllib.parse.urlencode(p),timeout=20) as r: d=json.load(r)
 if d.get('status')=='error' or 'error_code' in d: raise ValueError('API error')
 return d
def fred(s):
 try:
  a=[{'value':float(x['value']),'date':x['date']} for x in fetch('https://api.stlouisfed.org/fred/series/observations',{'series_id':s,'api_key':FRED,'file_type':'json','sort_order':'desc','limit':30})['observations'] if x['value']!='.']; a=[x for x in a if math.isfinite(x['value'])]; x=dict(a[0]); x.update(history=a,change=round(x['value']-a[1]['value'],6) if len(a)>1 else None,previous=a[1]['date'] if len(a)>1 else None,previous_value=a[1]['value'] if len(a)>1 else None); return x
 except Exception as e:return {'status':type(e).__name__}
def market_open(t):
 t=t.astimezone(ZoneInfo('America/New_York')); m=t.hour*60+t.minute; w=t.weekday()
 return (w==6 and m>=1080) or (w<4 and (m<1020 or m>=1080)) or (w==4 and m<1020)
def candles(interval,n):
 try:
  rejected=0; raw=fetch('https://api.twelvedata.com/time_series',{'symbol':'XAU/USD','interval':interval,'outputsize':500,'timezone':'UTC','apikey':TWELVE})['values']; rows={}
  for c in raw:
   try:
    t=dt(c['datetime']); end=t+timedelta(minutes=n); o,h,l,p=[float(c[k]) for k in ('open','high','low','close')]
    if not market_open(t) or not market_open(end-timedelta(seconds=1)):
     rejected+=1; continue
    if end>now() or not all(math.isfinite(v) and v>0 for v in (o,h,l,p)) or h<max(o,p) or l>min(o,p):continue
    rows[t.isoformat()]={'datetime':t.isoformat(),'close_time':end.isoformat(),'datetime_myt':t.astimezone(MYT).isoformat(),'open':o,'high':h,'low':l,'close':p}
   except (ValueError,KeyError,TypeError):continue
  a=sorted(rows.values(),key=lambda x:x['datetime']);
  if not a:return {'status':'No valid candles','fresh':False,'values':[],'count':0,'rejected_closed_market':rejected}
  a=a[-100:]; age=(now()-dt(a[-1]['close_time'])).total_seconds()/60
  return {'status':'OK' if len(a)>=20 else 'Insufficient candles','values':a,'count':len(a),'age_minutes':round(age,2),'rejected_closed_market':rejected,'fresh':market_open(now()) and len(a)>=20 and 0<=age<=2*n,'timezone':'UTC'}
 except Exception as e:return {'status':type(e).__name__,'fresh':False,'values':[]}
def macro_analysis(m):
 details=[]; score=0; valid=0
 for k,threshold,days in [('USD_Index',.05,7),('Real_Yield_10Y',.02,5),('Fed_Rate',.05,5)]:
  x=m.get(k,{})
  try:
   today=now().astimezone(ZoneInfo('America/New_York')).date(); observed=dt(x['date']).date(); age=(today-observed).days; business_age=sum((observed+timedelta(days=i)).weekday()<5 for i in range(1,max(0,age)+1)); c=x['change']; assert c is not None and 0<=age<=14 and business_age<=({'USD_Index':5,'Real_Yield_10Y':3,'Fed_Rate':3}[k])
   p=1 if c<=-threshold else -1 if c>=threshold else 0; score+=p;valid+=1;details.append({'indicator':k,'score':p,'age_days':age,'business_age':business_age,'change':c})
  except Exception:details.append({'indicator':k,'status':'数据不足或过期'})
 return {'direction':'数据不足' if valid<3 else '偏多' if score>=2 else '偏空' if score<=-2 else '中性或混合','score':score if valid==3 else None,'valid':valid,'total':3,'details':details}
TRUSTED=['reuters.com','apnews.com','cnbc.com','federalreserve.gov','eia.gov','opec.org','bbc.com','ft.com','marketwatch.com','bloomberg.com','investing.com','kitco.com','wsj.com','finance.yahoo.com','gold.org','imf.org','worldbank.org','bls.gov','bea.gov','treasury.gov','spglobal.com','barrons.com','economist.com','theguardian.com','aljazeera.com','nytimes.com']
def interpret(title):
 import re
 t=title.lower(); topics=[]; signals=[]; reasons=[]
 for pattern,label in [(r'gold|bullion','黄金'),(r'fed|federal reserve|interest rate','美联储与利率'),(r'inflation|cpi|pce','通胀'),(r'oil|opec|crude|brent','原油'),(r'dollar|usd','美元'),(r'yield|treasury','美债收益率'),(r'war|conflict|ceasefire','地缘风险')]:
  if re.search(pattern,t):topics.append(label)
 for pattern,side,reason in [(r'(?:fed|federal reserve).{0,25}(?:cuts rates|cut interest rates)','利多','降息可能降低黄金持有机会成本'),(r'(?:fed|federal reserve).{0,25}(?:raises rates|hikes rates)','利空','加息可能提高黄金持有机会成本'),(r'(?:dollar|treasury yields?) (?:falls?|weakens?|drops?|slides?)','利多','美元或收益率下行可能支持黄金'),(r'(?:dollar|treasury yields?) (?:rises?|strengthens?|jumps?|climbs?)','利空','美元或收益率上行可能压制黄金')]:
  if re.search(pattern,t):signals.append(side);reasons.append(reason)
 if re.search(r'\b(if|could|may|might|expects?|forecast|not|denies|whether)\b|\?',t):signals=[];reasons=[]
 impact=signals[0]+'（暂定）' if signals and len(set(signals))==1 else '未确认/混合'
 return {'summary_zh':'标题主题：'+('、'.join(topics) or '其他宏观新闻')+'。'+('；'.join(reasons) if reasons else '仅凭标题无法确定黄金影响。'),'impact':impact,'interpretation_type':'标题规则摘要，非全文翻译或独立核实'}
def news(history=None):
 history=dict(history or {}); current=now(); cutoff=current-timedelta(days=7)
 history={k:v for k,v in history.items() if dt(v)>=cutoff}
 result={'status':'未配置 NEWS_API_KEY','items':[],'diagnostics':{},'history':history}
 if not NEWS:return result
 try:
  rows=[]; totals=[]; errors=[]; requests=0
  for domains in [TRUSTED[:12],TRUSTED[12:]]:
   for page in (1,2):
    params={'q':'gold OR bullion OR "Federal Reserve" OR inflation OR oil OR OPEC OR "Treasury yields" OR dollar','domains':','.join(domains),'from':(current-timedelta(hours=48)).isoformat(),'sortBy':'publishedAt','language':'en','pageSize':100,'page':page}
    req=urllib.request.Request('https://newsapi.org/v2/everything?'+urllib.parse.urlencode(params),headers={'X-Api-Key':NEWS,'User-Agent':'GoldMonitor/2.3'})
    requests+=1
    try:
     with urllib.request.urlopen(req,timeout=12) as response: data=json.load(response)
     if data.get('status')!='ok':errors.append(str(data.get('code','unknown')));break
     batch=data.get('articles',[]);rows.extend(batch)
     if page==1:totals.append(data.get('totalResults',0))
     if len(batch)<100 or page*100>=data.get('totalResults',0):break
    except urllib.error.HTTPError as e:
     code='unknown'
     try:code=json.loads(e.read()).get('code','unknown')
     except Exception:pass
     errors.append(str(e.code)+':'+str(code));break
    except Exception as e:errors.append(type(e).__name__);break
  counts={'api_total':sum(totals),'received':len(rows),'requests':requests,'errors':'; '.join(errors),'rejected_source':0,'rejected_time':0,'invalid':0,'duplicate':0,'fresh':0,'delayed':0,'background':0}; seen=set()
  for x in rows:
   try:
    u=urllib.parse.urlsplit(x['url']); title=x['title'].strip(); host=u.hostname or ''; published=dt(x['publishedAt']); age=(current-published).total_seconds()/60
    if not title or u.scheme!='https':raise ValueError()
    if not 0<=age<=2880:counts['rejected_time']+=1;continue
    if not any(host==h or host.endswith('.'+h) for h in TRUSTED):counts['rejected_source']+=1;continue
    key=hashlib.sha256((host+u.path).encode()).hexdigest(); titlekey=hashlib.sha256(' '.join(title.lower().split()).encode()).hexdigest()
    if key in seen or titlekey in seen:counts['duplicate']+=1;continue
    seen.update([key,titlekey]); category='fresh' if age<=60 else 'delayed' if age<=1440 else 'background';counts[category]+=1
    new=category=='fresh' and key not in history and titlekey not in history
    if category=='fresh':history[key]=history[titlekey]=current.isoformat()
    result['items'].append({'title':title,'url':x['url'],'source':host,'publishedAt':published.isoformat(),'category':category,'new_candidate':new,'status':'待独立核实',**interpret(title)})
   except (ValueError,TypeError,KeyError,AttributeError):counts['invalid']+=1
  result['items'].sort(key=lambda x:x['publishedAt'],reverse=True); result.update(status='部分检索成功，非独立验证' if errors and rows else 'API异常' if errors else '已检索，非独立验证',diagnostics=counts)
 except urllib.error.HTTPError as e:
  code='unknown'
  try:code=json.loads(e.read()).get('code','unknown')
  except Exception:pass
  result.update(status='API异常',diagnostics={'http_status':e.code,'code':code})
 except Exception as e:result.update(status='API异常',diagnostics={'error_type':type(e).__name__})
 return result
def contiguous(a,n):return all((dt(y['close_time'])-dt(x['close_time'])).total_seconds()==n*60 for x,y in zip(a,a[1:]))
def technical(a,b,m,t=None):
 t=t or now(); r={'signal':'WAIT','M15':'未验证','M5':'未验证','entry_zone':None,'SL':None,'TP':None,'readiness':0,'checks':{},'reason':'行情过期或不足'}
 if not a.get('fresh') or not b.get('fresh'):return r
 A=a['values'];B=b['values']; y=B[-1]; p=y['close']; prev=A[-21:-1]; support=min(c['low'] for c in prev); resistance=max(c['high'] for c in prev); atr=sum(c['high']-c['low'] for c in A[-14:])/14
 side='BUY' if m['direction']=='偏多' else 'SELL' if m['direction']=='偏空' else None
 r.update(support=support,resistance=resistance,range_proxy=atr,side=side,early_zone=[round(support,2),round(support+atr,2)] if side=='BUY' else [round(resistance-atr,2),round(resistance,2)] if side=='SELL' else None)
 checks={'行情有效':True,'宏观方向':bool(side),'纽约时段':session(t),'接近观察区域':bool(side and (abs(p-support)<=atr if side=='BUY' else abs(p-resistance)<=atr)),'M15确认':False,'M5回踩':False,'结构有效':False};r['checks']=checks
 for i in range(len(A)-1,max(4,len(A)-4),-1):
  x=A[i]; prev=A[i-5:i]; hi=max(c['high'] for c in prev);lo=min(c['low'] for c in prev)
  if not contiguous(prev+[x],15) or not 0<=(t-dt(x['close_time'])).total_seconds()<=2700:continue
  s='BUY' if x['close']>hi and x['close']>x['open'] else 'SELL' if x['close']<lo and x['close']<x['open'] else None
  if not s or s!=side:continue
  level=hi if s=='BUY' else lo; tol=level*.0005;checks['M15确认']=True;r['M15']=s+' 突破';r['reference_level']=level
  after=[c for c in B if dt(c['datetime'])>=dt(x['close_time'])];r['M5']='等待回踩'
  if not after or dt(after[0]['datetime'])!=dt(x['close_time']) or not contiguous(after,5):break
  for j,c in enumerate(after):
   if not 0<=(t-dt(c['close_time'])).total_seconds()<=1800:continue
   buy=s=='BUY'; hit=abs((c['low'] if buy else c['high'])-level)<=tol and (c['close']>level and c['close']>c['open'] if buy else c['close']<level and c['close']<c['open'])
   if not hit:continue
   checks['M5回踩']=True;r['M5']='回踩确认';sl=min(x['low'],c['low'])-.01 if buy else max(x['high'],c['high'])+.01; low,high=sorted([level,c['close']]); entry=high if buy else low;risk=abs(entry-sl)
   held=all(z['low']>sl and z['close']>=level if buy else z['high']<sl and z['close']<=level for z in after[j:]); checks['结构有效']=held and low<=p<=high and risk>0 and all(session(dt(z['close_time'])-timedelta(seconds=1)) for z in [x,c]);
   if checks['结构有效'] and checks['纽约时段']:
    r.update(signal=s+' WATCH',entry_zone=[round(low,2),round(high,2)],SL=round(sl,2),TP=[round(entry+(1 if buy else -1)*risk*k,2) for k in (1,2,3)],reason='技术与宏观一致；新闻未独立验证',setup_id=s+':'+x['close_time'])
   break
  break
 if r['M15']=='未验证':r['M15']='未确认方向突破'
 if r['signal']=='WAIT':
  r['reason']='等待宏观、时段或技术条件'
  if side and checks['纽约时段'] and (checks['接近观察区域'] or checks['M15确认']):r['signal']='PREPARE '+side
 r['readiness']=round(100*sum(checks.values())/len(checks));return r
def main():
 macro={k:fred(v) for k,v in {'Brent':'DCOILBRENTEU','WTI':'DCOILWTICO','USD_Index':'DTWEXBGS','Real_Yield_10Y':'DFII10','Inflation_10Y':'T10YIE','Fed_Rate':'DFF','CPI':'CPIAUCSL','Core_PCE':'PCEPILFE'}.items()}; a=candles('15min',15);b=candles('5min',5);m=macro_analysis(macro);g={};
 if a.get('values'):
  c=a['values'][-1];g={'price':c['close'],'datetime':c['datetime'],'close_time':c['close_time'],'source':'Twelve Data','fresh':a['fresh'],'price_type':'Closed M15 candle'}
 path=Path('data/state.json');old={}
 try:old=json.loads(path.read_text())
 except Exception:pass
 # Never reuse a pre-upgrade weekend quote as a valid cache.
 cached=old.get('gold',{})
 try:
  valid_cache=old.get('version') in ('2.2','2.3') and math.isfinite(float(cached['price'])) and float(cached['price'])>0 and market_open(dt(cached['datetime'])) and market_open(dt(cached['close_time'])-timedelta(seconds=1)) and dt(cached['close_time'])<=now() and (dt(cached['close_time'])-dt(cached['datetime'])).total_seconds()==900
  if valid_cache and (not g or dt(cached['close_time'])>dt(g['close_time'])):g=dict(cached,fresh=False,price_type='Cached historical M15 close')
 except (KeyError,ValueError,TypeError):pass
 if g and not g.get('fresh'):g['price_type']='Historical M15 close'
 history=old.get('level_history',{}); events=[]
 if b.get('fresh'):
  for x,y in zip(b['values'],b['values'][1:]):
   t=dt(y['close_time']);age=(now()-t).total_seconds()/60
   if not 0<=age<=60 or not session(dt(y['datetime'])) or not session(t-timedelta(seconds=1)) or not contiguous([x,y],5):continue
   for l in LEVELS:
    direction='UP' if x['close']<l<=y['close'] else 'DOWN' if x['close']>l>=y['close'] else None; key=str(l)
    if direction and t.isoformat()>history.get(key,{}).get('time',''):
     prior=history.get(key,{}).get('direction');history[key]={'time':t.isoformat(),'direction':direction}
     if prior!=direction:events.append({'level':l,'direction':direction,'time':t.isoformat()})
 state={'version':'2.3','updated_myt':now().astimezone(MYT).isoformat(),'gold':g,'macro':macro,'macro_analysis':m,'technical':technical(a,b,m),'candles':{'M15':a,'M5':b},'news':news(old.get('news',{}).get('history',{})),'level_history':history,'level_events':events,'previous_update':old.get('updated_myt')};path.parent.mkdir(exist_ok=True);path.write_text(json.dumps(state,ensure_ascii=False,indent=2));print('GOLD AI PRO V2.3',state['technical']['signal'])
if __name__=='__main__':main()
