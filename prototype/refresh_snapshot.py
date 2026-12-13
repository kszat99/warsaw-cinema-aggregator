"""Refresh the local prototype from stored public API data, never cinema websites."""

import argparse
import json
import subprocess
from pathlib import Path

PROGRAMME = r'''
import json,sys
from datetime import datetime,timedelta
from urllib.parse import urlencode
from urllib.request import urlopen
from urllib.error import HTTPError
from zoneinfo import ZoneInfo

def read(path, **query):
    url='http://127.0.0.1:8000/api/v1/'+path
    if query:url+='?'+urlencode(query)
    with urlopen(url,timeout=30) as response:return json.load(response)

query={} if SELECTED=='all' else {'date':SELECTED}
page=read('movies',limit=50,**query)
revision=page['grouping_revision']
snapshot=page['snapshot']
if not snapshot:raise RuntimeError('No published programme')
dates=read('dates',snapshot_id=snapshot['id'])
today=datetime.now(ZoneInfo('Europe/Warsaw')).date()
allowed={str(today+timedelta(days=i)) for i in range(DAYS)}
dates['dates']=[day for day in dates['dates'] if day['date'] in allowed]
catalogue=read('cinemas')
offset=0
movies=[]
while True:
    for movie in page['movies']:
        movie['screenings']=[s for s in movie['screenings'] if datetime.fromisoformat(s['starts_at']).astimezone(ZoneInfo('Europe/Warsaw')).date().isoformat() in allowed]
        if not movie['screenings']:continue
        movie['screening_count']=len(movie['screenings'])
        for screening in movie['screenings']:
            availability=screening.get('availability')
            if availability:
                screening['availability']={key:availability[key] for key in ('capability','booking_status','last_counts','latest_valid','freshness')}
        movies.append(movie)
    if page['next_offset'] is None:break
    if not offset < page['next_offset'] <= 5000:raise RuntimeError('Invalid page offset')
    offset=page['next_offset']
    page=read('movies',limit=50,offset=offset,snapshot_id=snapshot['id'],grouping_revision=revision,**query)
    if page['snapshot']['id']!=snapshot['id'] or page['grouping_revision']!=revision:
        raise RuntimeError('Programme changed during pagination')
result=dict(as_of=dates['as_of'],snapshot=snapshot,dates=dates['dates'],cinemas=catalogue['cinemas'],movies=movies)
'''

REMOTE = "SELECTED='all'\n" + PROGRAMME + r'''
discovery=read('discovery')

candidates={m['film']['tmdb_id'] for m in movies if m.get('film') and m['film'].get('tmdb_id')}
for shelf in discovery['lists']:
    candidates.update(item['tmdb_id'] for item in shelf['items'] if item.get('tmdb_id'))
ratings={};errors=[];unavailable=[]
for index,identity in enumerate(sorted(candidates),1):
    try:ratings[identity]=read(f'films/{identity}/ratings')['ratings']
    except HTTPError as error:
        (unavailable if error.code==404 else errors).append(identity)
    except Exception:errors.append(identity)
    if index%25==0:print(f'Read stored ratings: {index}/{len(candidates)}',file=sys.stderr,flush=True)
if not movies:raise RuntimeError('No films in requested week; previous snapshot retained')
json.dump(dict(**result,discovery=discovery['lists'],ratings=ratings,rating_errors=errors,rating_unavailable=unavailable,preview_days=DAYS),sys.stdout,ensure_ascii=False,separators=(',',':'))
'''


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('host')
    parser.add_argument('-i','--identity',type=Path,required=True)
    parser.add_argument('--days',type=int,choices=range(1,15),default=7)
    args=parser.parse_args()
    result=subprocess.run([
        'ssh','-i',str(args.identity),'-o','IdentitiesOnly=yes','-o','BatchMode=yes',
        '-o','ConnectTimeout=8',args.host,'/opt/cinema-pilot/.venv/bin/python -',
    ],input=f'DAYS={args.days}\n'+REMOTE,stdout=subprocess.PIPE,text=True,encoding='utf-8',timeout=600,check=True)
    data=json.loads(result.stdout)
    output=Path(__file__).with_name('snapshot.json')
    pending=output.with_suffix('.json.tmp')
    pending.write_text(json.dumps(data,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
    pending.replace(output)
    print(f"Saved {len(data['movies'])} film groups, {sum(len(m['screenings']) for m in data['movies'])} screenings, {len(data['ratings'])} rating records; {len(data['rating_errors'])} rating errors")


if __name__=='__main__':main()
