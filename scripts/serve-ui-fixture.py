"""Explicit UI-test server: fake Auth/REST + disposable Hermes fixtures, loopback only.
Never used by backend.run; never reads the operator's Hermes or Supabase account.
Test login: operator@example.test / Fixture-Only-123; empty@example.test same password.
"""
import argparse
import base64
import json
import re
import hashlib
import html
import sys
import tempfile
import time
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import httpx
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, HTMLResponse
from backend.app import create_app
from backend.platform import Settings, SupabaseGateway, HermesBindings
from backend.hermes import HermesReader
from backend.operations import BrokerError
from backend.office_actions import ActivityBatch, OfficeActions
from backend.office_routines import OfficeRoutines
from backend.memory_view import MemoryView, DELIMITER, fingerprint
from scripts.workspace_structure_fixture import StructureFixture, prepare_state, read_manifest

PORT=4198
A='a1000000-0000-0000-0000-000000000001'; B='b1000000-0000-0000-0000-000000000001'
AA='a2000000-0000-0000-0000-000000000001'; AB='a2000000-0000-0000-0000-000000000002'; BB='b2000000-0000-0000-0000-000000000001'
U='a0000000-0000-0000-0000-000000000001'; EMPTY='c0000000-0000-0000-0000-000000000001'
WORK_REVIEWER = 'a0000000-0000-0000-0000-000000000002'
PASSWORDS={uid:hashlib.sha256(b'Fixture-Only-123').hexdigest() for uid in (U,EMPTY)}
USERS={U:{'id':U,'email':'operator@example.test','aud':'authenticated','role':'authenticated','is_anonymous':False}, EMPTY:{'id':EMPTY,'email':'empty@example.test','aud':'authenticated','role':'authenticated','is_anonymous':False}}
def jwt(uid):
    encode=lambda v:base64.urlsafe_b64encode(json.dumps(v).encode()).decode().rstrip('=')
    return encode({'alg':'HS256','typ':'JWT'})+'.'+encode({'sub':uid,'exp':int(time.time())+3600,'role':'authenticated'})+'.fixture-not-a-real-signature'
TOKENS={uid:jwt(uid) for uid in USERS}
def identity(headers):
    token=headers.get('authorization','').removeprefix('Bearer ')
    return next((uid for uid,t in TOKENS.items() if t==token),None)
ORGS=[{'id':A,'name':'Empresa A · teste','slug':'fixture-a'},{'id':B,'name':'Empresa B · teste','slug':'fixture-b'}]
AGENTS=[{'id':AA,'organization_id':A,'name':'Agente A · teste','role':'Validação de acesso','status':'active'},{'id':AB,'organization_id':A,'name':'Assistente de operações','role':'Operações e entregas','status':'active'},{'id':BB,'organization_id':B,'name':'Agente B · teste','role':'Validação de acesso','status':'active'}]
AGENTS=[row for row in AGENTS if row['id']!=AB]
MEMBERS=[{'organization_id':A,'user_id':U,'role':'owner','status':'active'},{'organization_id':B,'user_id':U,'role':'viewer','status':'active'}]
INVITES=[]
def people_rpc(name, uid, body):
    """In-memory answers of organization_people.sql and organization_invites.sql, for the screens only."""
    if name.startswith('organization_invite_') and 'token' in body:
        invite=next((i for i in INVITES if i['token']==body['token']),None)
        if name=='organization_invite_preview':
            return [{'organization_name':ORGS[0]['name'],**{k:invite[k] for k in ('email','role','expires_at')}}] if invite else []
        if not invite:return [{'outcome':'invalid','organization_id':None}]
        if USERS[uid]['email']!=invite['email']:return [{'outcome':'other_account','organization_id':None}]
        INVITES.remove(invite);MEMBERS.append({'organization_id':A,'user_id':uid,'role':invite['role'],'status':'active'})
        return [{'outcome':'accepted','organization_id':A}]
    if name=='organization_people':
        return [{'id':m['user_id'],'name':USERS[m['user_id']].get('user_metadata',{}).get('full_name') or 'Operador de teste','email':USERS[m['user_id']]['email'],
                 'role':m['role'],'status':m['status'],'changed_at':None,'changed_by_you':None} for m in MEMBERS if m['organization_id']==A]
    if name=='organization_invites':
        return [{**{k:i[k] for k in ('id','email','role','expires_at')},'created_at':i['expires_at'],'expired':False} for i in INVITES]
    if name=='organization_invite_create':
        email=body['invited_email']
        if any(USERS[m['user_id']]['email']==email for m in MEMBERS if m['organization_id']==A):return [{'outcome':'member','token':None}]
        INVITES[:]=[i for i in INVITES if i['email']!=email]
        INVITES.append({'id':str(uuid4()),'email':email,'role':body['invited_role'],'token':uuid4().hex+uuid4().hex,
                        'expires_at':(datetime.now(timezone.utc)+timedelta(days=7)).isoformat()})
        return [{'outcome':'created','token':INVITES[-1]['token']}]
    if name=='organization_invite_cancel':
        INVITES[:]=[i for i in INVITES if i['id']!=body['target_invite_id']]
        return 'cancelled'
    return None
def upstream(request):
    uid=identity(request.headers)
    name=request.url.path.removeprefix('/rest/v1/rpc/')
    if request.method=='POST' and (uid or name=='organization_invite_preview'):
        answer=people_rpc(name,uid,json.loads(request.content))
        if answer is not None:return httpx.Response(200,json=answer)
    if not uid:return httpx.Response(401,json={'message':'Invalid fixture token'})
    path=request.url.path
    if path=='/auth/v1/user':return httpx.Response(200,json=USERS[uid])
    if path == '/rest/v1/rpc/organization_work_members':
        org = request.url.params.get('target_organization_id')
        if uid != U or org not in (A, B) or request.url.params.get('page_offset', '0') != '0':
            return httpx.Response(200, json=[])
        rows = [{'id': U, 'name': 'Operador de teste', 'role': next(m['role'] for m in MEMBERS if m['organization_id'] == org and m['user_id'] == U)}]
        if org == A:
            rows.append({'id': WORK_REVIEWER, 'name': 'Marina · teste', 'role': 'operator'})
        return httpx.Response(200, json=rows)
    if path=='/rest/v1/memberships':rows=[m for m in MEMBERS if m['user_id']==uid]
    elif path=='/rest/v1/organizations':rows=[o for o in ORGS if any(m['user_id']==uid and m['organization_id']==o['id'] for m in MEMBERS)]
    elif path=='/rest/v1/agents':rows=[a for a in AGENTS if any(m['user_id']==uid and m['organization_id']==a['organization_id'] for m in MEMBERS)]
    else:return httpx.Response(404,json={})
    for key,value in request.url.params.items():
        if value.startswith('eq.'):rows=[r for r in rows if r.get(key)==value[3:]]
    return httpx.Response(200,json=rows)


class FixtureOperations:
    """Disposable command transport; deliberately never imports the real Hermes."""
    def __init__(self, entries):
        self.homes={(e['organization_id'],e['agent_id']):Path(e['hermes_home']) for e in entries}
        self.receipts={}
        self.profile_managers={}
        from backend.agent_profiles import AgentProfiles
        from backend.test_agent_profiles import FakeNative
        labels=[('default','Steve','Direção'),('comercial','Diretor Comercial','Comercial'),('diagnostic-lead','Diagnóstico','Diagnóstico'),('doers-marketing','Marketing','Marketing'),('front-office','Atendimento','Atendimento'),('ops-operator','Operações','Operações'),('organizer','Organização','Organização'),('product-engineer','Engenharia de Produto','Produto'),('project-manager','Gestão de Projetos','Projetos'),('visual-production-director','Produção Visual','Criação')]
        for key,home in self.homes.items():
            native=FakeNative()
            native.profiles={pid:dict(soul='Você é '+name+'. Ajude com as atividades de '+dept+'.',native_revision='1',integrations=[]) for pid,name,dept in labels}
            seeds=[dict(id=pid,name=name,role='Assistente de '+dept,department=dept) for pid,name,dept in labels]
            self.profile_managers[key]=AgentProfiles(home, ':memory:', seeds, native=native)
    def snapshot(self, home):
        value=HermesReader(home).snapshot()
        raw=json.loads((home/'cron/jobs.json').read_text())['jobs']
        revisions={j['id']:hashlib.sha256(json.dumps(j,sort_keys=True).encode()).hexdigest() for j in raw}
        for r in value['routines']:
            r['revision']=revisions[r['id']]
            r['capabilities']={'toggle':True,'edit':True,'run':False}
        value['capabilities']={'toggle':True,'edit':True,'run':False}
        return value
    def request(self, operation, organization_id, agent_id, **kwargs):
        profile=kwargs.get('profile_id')
        manager=self.profile_managers.get((organization_id,agent_id))
        if profile is not None:
            if manager is None:raise BrokerError('not_found',404)
            manager.get(profile)
        result=self._request(operation,organization_id,agent_id,**kwargs)
        return result|{'profile_id':profile} if profile is not None else result
    def _request(self, operation, organization_id, agent_id, **kwargs):
        profile=kwargs.pop('profile_id',None)
        home=self.homes.get((organization_id,agent_id))
        if home is None:raise BrokerError('not_found',404)
        if profile not in (None,'default'):
            home=home/'profiles'/profile
            if not home.exists():
                (home/'cron').mkdir(parents=True)
                (home/'cron/jobs.json').write_text(json.dumps({'jobs':[]}))
                (home/'memories').mkdir()
                (home/'memories/MEMORY.md').write_text('Memória própria de '+profile)
                (home/'memories/USER.md').write_text('Preferências próprias de '+profile)
        manager=self.profile_managers[(organization_id,agent_id)]
        if operation=='profiles_list':return manager.list()
        if operation=='profiles_create':manager.create(kwargs['body'],kwargs['actor_id']);return manager.list()
        if operation=='profiles_patch':manager.patch(kwargs['profile_id'],kwargs['body'],kwargs['actor_id']);return manager.list()
        if operation=='profiles_visibility':manager.set_visibility(kwargs['body'],kwargs['actor_id']);return manager.list()
        if operation=='snapshot':return self.snapshot(home)
        if operation=='processes' and profile not in (None,'default'):return {'processes':[],'source':'hermes-server','capabilities':{}}
        if operation=='processes':
            return {'source':'hermes-server','observed_at':datetime.now(timezone.utc).isoformat(),'coverage_label':'Processos fictícios para validação.','processes':[{'id':'meeting-prep','name':'Preparação de reuniões','description':'Organiza contexto e decisões antes de um encontro.','category':'Operações','enabled':True,'capabilities':{'toggle':False,'edit':False},'sections':[{'title':'Etapas','body':'1. Consulte a agenda.\n2. Reúna **decisões anteriores**.\n3. Prepare a pauta.'},{'title':'Entregas','body':'- Pauta organizada\n- Pendências destacadas\n\n| Entrada | Saída |\n| --- | --- |\n| Agenda | Pauta |\n\n<script>window.fixtureUnsafe=true</script>'}]}],'capabilities':{'toggle':False,'edit':False}}
        if operation=='office':
            now=datetime.now(timezone.utc).isoformat()
            labels=[('default','Steve','Direção'),('comercial','Diretor Comercial','Comercial'),('diagnostic-lead','Diagnóstico','Diagnóstico'),('doers-marketing','Marketing','Marketing'),('front-office','Atendimento','Atendimento'),('ops-operator','Operações','Operações'),('organizer','Organização','Organização'),('product-engineer','Engenharia de Produto','Produto'),('project-manager','Gestão de Projetos','Projetos'),('visual-production-director','Produção Visual','Criação')]
            profiles=[{'id':id,'name':label,'role':'Perfil interno de teste','department':dept,'status':'working' if i==0 else 'idle','active_work_count':1 if i==0 else 0,'active_work':[{'kind':'chat','started_at':now,'elapsed_seconds':5}] if i==0 else [],'observed_at':now,'served':True,'routines':{'available':i==0,'total':1 if i==0 else None,'enabled':1 if i==0 else None,'paused':0 if i==0 else None},'capabilities':{'chat':False,'run':False}} for i,(id,label,dept) in enumerate(labels)]
            existing={p['id']:p for p in profiles}
            profiles=[existing.get(p['id'],dict(status='idle',active_work_count=0,active_work=[],observed_at=now,served=True,routines={},capabilities={}))|p for p in manager.summary()]
            return {'source':'hermes-server','read_only':True,'observed_at':now,'source_updated_at':now,'poll_interval_seconds':15,'freshness':'fresh','runtime':{'status':'running','last_seen_at':now},'profiles':profiles,'summary':{'profiles':10,'working':1,'idle':9,'unknown':0,'active_work_count':1},'capabilities':{'chat':False,'run':False}}
        if operation=='memory':return MemoryView(home).snapshot(editable=True)
        if operation=='memory_mutate':
            change=kwargs['change']
            def edit(_home,node_id,text):
                section=node_id.split(':')[1];path=home/'memories'/('MEMORY.md' if section=='memory' else 'USER.md')
                entries=path.read_text().split(DELIMITER)
                at=next((i for i,value in enumerate(entries) if fingerprint(value)==node_id.split(':')[-1]),None)
                if at is None:return {'ok':False,'message':'stale memory'}
                entries[at]=text;path.write_text(DELIMITER.join(entries));return {'ok':True}
            return MemoryView(home,native_editor=edit).edit(kwargs['node_id'],change['text'],change['revision'])
        if operation=='runtime' and profile not in (None,'default'):return {'source':'hermes-server','scheduler':{'status':'unknown'},'connections':[],'capabilities':{}}
        if operation=='runtime':
            return {'source':'hermes-server','observed_at':datetime.now(timezone.utc).isoformat(),
                    'gateway_state':'running','status':'running','fresh':True,
                    'scheduler':{'status':'observed','last_seen_at':datetime.now(timezone.utc).isoformat()},
                    'connections':[{'kind':'whatsapp','label':'WhatsApp','status':'connected','detail':'Canal fictício conectado.'},{'kind':'slack','label':'Slack','status':'disconnected','detail':'Canal fictício desconectado.'}],
                    'channels':[{'id':'whatsapp','name':'WhatsApp','state':'connected','status':'connected'},
                                {'id':'slack','name':'Slack','state':'disconnected','status':'disconnected'}],
                    'capabilities':{'toggle':True,'edit':True,'pair_whatsapp':False,'provider_connect':False},
                    'provider':{'status':'not_checked','label':'Provedor não verificado nesta consulta'}}
        if operation=='mutate':
            change=kwargs['change'];job_id=kwargs['job_id'];key=(organization_id,agent_id,change['idempotency_key'])
            if key in self.receipts:return self.receipts[key]
            payload=json.loads((home/'cron/jobs.json').read_text());job=next((j for j in payload['jobs'] if j['id']==job_id),None)
            if job is None:raise BrokerError('not_found',404)
            revision=hashlib.sha256(json.dumps(job,sort_keys=True).encode()).hexdigest()
            if revision!=change['revision']:raise BrokerError('stale_revision',409)
            if 'enabled' in change:job.update(enabled=change['enabled'],state='scheduled' if change['enabled'] else 'paused')
            if 'name' in change:job['name']=change['name'].strip()
            if 'schedule' in change:
                job['schedule']={'kind':'cron','expr':change['schedule']['expression'],'timezone':change['schedule']['timezone']}
                job['timezone']=change['schedule']['timezone']
            payload['updated_at']=datetime.now(timezone.utc).isoformat()
            (home/'cron/jobs.json').write_text(json.dumps(payload))
            result=self.snapshot(home);self.receipts[key]=result;return result
        raise BrokerError('not_found',404)


FIXTURE_STEPS=[(.02,'text','Vou conferir o formulário antes de mexer.'),(.08,'read_file','/fixture/site/contato.html',.02),(.12,'read_file','/fixture/site/contato.js',.02),
    (.17,'thought','O envio aceita telefone vazio. Falta a validação e um teste.'),(.22,'patch','/fixture/site/contato.js',.03),(.28,'terminal','npm test -- contato',.14,True),
    (.46,'patch','/fixture/site/contato.js',.03),(.52,'terminal','npm test -- contato',.12)]
FIXTURE_ANSWER='## Resumo\nO formulário agora avisa quando o telefone fica vazio, e os testes passaram.\n\n## O que mudou\n- O campo de telefone é obrigatório.\n- A mensagem de erro aparece ao lado do campo.\n\n## Próximos passos\n1. Revisar a mudança.\n2. Publicar quando fizer sentido.'


class FixtureNativeOffice:
    """Time-based in-memory native protocol; no model, credentials or outbound I/O."""
    def __init__(self):
        self.runs={};self.keys={};self.lock=threading.RLock()

    def remove_session(self,profile,sid):
        pass  # Nothing is kept here beyond the run itself.

    def request(self,profile,method,run_id=None,action=None,body=None,key=None):
        with self.lock:
            if method=='POST' and run_id is None:
                if key not in self.keys:
                    run_id='run_'+uuid4().hex;self.keys[key]=run_id
                    prompt=str((body or {}).get('input',''))
                    self.runs[run_id]={'run_id':run_id,'status':'running','started':time.monotonic(),'session':(body or {}).get('session_id'),'ask':prompt,'steers':[],
                                       'profile':profile,'consolidation':prompt.startswith('Consolide'),
                                       'force_failure':'FIXTURE_FAIL' in prompt and profile=='comercial',
                                       'decision':'FIXTURE_DECISAO' in prompt,'lasts':40 if 'FIXTURE_LENTO' in prompt else 8,'live':'FIXTURE_LENTO' in prompt}
                return {'run_id':self.keys[key],'status':'started'}
            row=self.runs[run_id]
            if action=='stop':row['status']='cancelled'
            if action=='steer':
                if row['status']!='running':raise BrokerError('native_office_rejected',409)
                at=(time.monotonic()-row['started'])/row['lasts'];row['steers'].append((at,body['input']))
                return {'object':'hermes.run.steer','run_id':run_id,'accepted':True}
            if action=='approval':row.update(status='running',decision=False,started=time.monotonic())
            if row['status']=='running' and row.get('decision') and time.monotonic()-row['started']>=2:
                row.update(status='waiting_for_approval',pending_controls=[{'kind':'approval','request_id':'fixture-1',
                    'description':'Quero gerar a planilha fictícia da campanha.','command':'python gerar_planilha.py --teste'}])
            late=self.late(row)
            if row['status']=='running' and time.monotonic()-row['started']>=row['lasts']+(6 if late else 0):
                row['status']='failed' if row['force_failure'] else 'completed'
                row['output']=FIXTURE_ANSWER if row['live'] else ('Falha fictícia para conferir a recuperação.' if row['force_failure'] else
                    '## Resumo\nResultado fictício para validação da interface.\n\n## Decisões\n- Priorizar uma entrega clara.\n- Definir responsáveis antes de executar.\n\n## Próximos passos\n1. Revisar a proposta.\n2. Solicitar o trabalho na conversa com o perfil responsável.\n\n## Pendências\nNenhuma ação externa foi executada.' if row['consolidation'] else
                    'Contribuição fictícia de '+profile+': organizar as prioridades, registrar decisões e validar o próximo passo.')
            if late and row['status']=='completed':row['output']='Feito, com a sua orientação: '+late
            return {k:v for k,v in row.items() if k in ('run_id','status','output') or k=='pending_controls' and row['status']=='waiting_for_approval'}

    @staticmethod
    def late(row):
        """Guidance that came with no step left is answered right after, in the same run, as Hermes does."""
        return '\n'.join(text for at,text in row['steers'] if not row['live'] or at>=.52)

    def history(self,_profile,session,limit,offset=0):
        with self.lock:
            rows=[]
            for row in self.runs.values():
                if row['session']!=session:continue
                late=self.late(row);between='\n'.join(text for at,text in row['steers'] if row['live'] and at<.52)
                rows+=[{'role':'user','content':row['ask']}]
                if between:rows+=[{'role':'tool','content':'{}'},{'role':'user','content':'[OUT-OF-BAND USER MESSAGE]\n'+between+'\n[/OUT-OF-BAND USER MESSAGE]'}]
                if late:rows+=[{'role':'assistant','content':FIXTURE_ANSWER if row['live'] else 'Primeira resposta fictícia.'},{'role':'user','content':late}]
                rows+=[{'role':'assistant','content':row.get('output','')}]
            end=len(rows)-offset
            return rows[max(0,end-limit):max(0,end)]

    def activity(self,_profile,run_id,after=-1):
        """The same events the native stream sends, by the clock of a slow fictional answer."""
        with self.lock:
            row=self.runs[run_id];ended=row['status'] not in ('running','waiting_for_approval')
            at=2 if ended else (time.monotonic()-row['started'])/row['lasts'];events=[]
            def add(when,name,**fields):events.append((when,{'event':name,**fields}))
            for when,_text in row['steers']:add(when,'run.steered',accepted=True)
            for index,(start,kind,value,*rest) in enumerate(FIXTURE_STEPS if row['live'] else []):
                if at<start:continue
                if kind=='text':
                    for word in value.split(' '):add(start,'message.delta',delta=word+' ')
                elif kind=='thought':add(start,'reasoning.available',text=value)
                else:
                    add(start,'tool.started',tool=kind,preview=value,tool_call_id=f'c{index}')
                    if at>=start+rest[0]:add(start+rest[0],'tool.completed',tool=kind,duration=rest[0]*row['lasts'],error=len(rest)>1,tool_call_id=f'c{index}')
            if row['live']:
                words=re.findall(r'\S+\s*',FIXTURE_ANSWER);count=max(0,int((at-.66)/.32*len(words)))
                for index,word in enumerate(words[:count]):add(.66+index*.32/len(words),'message.delta',delta=word)
            if self.late(row) and at>=1.05:add(1.05,'message.delta',delta='\n\nFeito, com a sua orientação: '+self.late(row)+' ')
            if ended:add(3,'run.'+row['status'])
            events=[{**event,'seq':seq} for seq,(_when,event) in enumerate(sorted(events,key=lambda item:item[0]))]
            page=ActivityBatch(event for event in events if event['seq']>after);page.complete=ended
            return page


class FixtureRoutines(OfficeRoutines):
    """Routines of the channels over an agent that lives in memory and takes a few seconds to answer."""
    SECONDS=6
    REPORT=('### Relatório da semana\n\n14 a 20 de dezembro. Chegaram **42 contatos novos**, 20% a mais que na semana anterior.\n\n'
            '| Campanha | Contatos | Investido | Por contato |\n|---|---|---|---|\n| Férias | 19 | R$ 380 | R$ 20 |\n| Indicação | 14 | R$ 210 | R$ 15 |\n| Busca | 9 | R$ 292 | R$ 32 |\n\n'
            '#### O que mudou\n\n- Férias quase dobrou depois das fotos novas.\n- Busca caiu e ficou mais cara por contato.\n\n'
            '#### Sugestão para esta semana\n\nLevar parte do valor de busca para férias e comparar de novo na segunda.')
    available=True
    jobs={}

    def _control(self,operation,context,profile,**kwargs):
        change=kwargs.get('change') or {}
        if operation=='routine_create':
            job=uuid4().hex[:12]
            self.jobs[job]={key:change[key] for key in ('name','prompt','schedule')}|{'enabled':True,'revision':uuid4().hex*2,'asked':None,'runs':[]}
            return {'command':{'routine_id':job}}
        if operation=='routine_runs':
            return {'routines':{job:self.state(self.jobs.get(job),after) for job,after in kwargs['jobs'].items()}}
        job=self.jobs.get(kwargs['job_id'])
        if job is None:raise BrokerError('not_found',404)
        if change['revision']!=job['revision']:raise BrokerError('stale_revision',409)
        if operation=='routine_remove':del self.jobs[kwargs['job_id']];return {}
        if operation=='routine_run':
            if not job['enabled']:raise BrokerError('routine_off',409)
            job['asked']=time.time();return {}
        job.update({key:change[key] for key in ('name','prompt','schedule','enabled') if key in change},revision=uuid4().hex*2);return {}

    def state(self,job,after):
        if job is None:return None
        if job['asked'] and time.time()-job['asked']>self.SECONDS:
            job['runs'].append(self.result(job['prompt'],time.time()));job['asked']=None
        now=datetime.now(ZoneInfo('America/Sao_Paulo'));minute,hour,*_,days=job['schedule']['expression'].split()
        wanted=range(8) if days=='*' else range(1,6) if days=='1-5' else [int(day)%7 for day in days.split(',')]
        moments=[(now+timedelta(days=ahead)).replace(hour=int(hour),minute=int(minute),second=0,microsecond=0) for ahead in range(9)]
        following=next(moment for moment in moments if moment>now and moment.isoweekday()%7 in wanted)
        return {key:job[key] for key in ('name','prompt','schedule','enabled','revision')}|{
            'next_run_at':following.isoformat() if job['enabled'] else None,'busy':job['asked'] is not None,
            'runs':[run for run in job['runs'] if run['finished_at']>after]}

    def result(self,prompt,at):
        """A word in the request chooses what the fictional agent leaves."""
        status='failed' if 'falhe' in prompt.lower() else 'quiet' if 'novidade' in prompt.lower() else 'done'
        return {'id':uuid4().hex,'finished_at':at,'status':status,'text':self.REPORT if status=='done' else ''}


class FixtureOfficeActions:
    """The actual bridge/state machine over disposable SQLite and fake native runs."""
    def __init__(self,bindings,database=None):
        profiles=['default','comercial','diagnostic-lead','doers-marketing','front-office','ops-operator','organizer','product-engineer','project-manager','visual-production-director']
        config={'bindings':[dict(organization_id=e['organization_id'],agent_id=e['agent_id'],profiles=profiles) for e in bindings]}
        database=database or Path(bindings[0]['hermes_home']).parent/'office-actions.sqlite'
        self.actions=OfficeActions(config,str(database),native=FixtureNativeOffice())
        self.actions.channels.routines.__class__=FixtureRoutines
        self.worker=threading.Thread(target=self.actions.work,daemon=True)
        self.worker.start()
        self.follower=threading.Thread(target=self.actions.live.follow_forever,daemon=True)
        self.follower.start()
        threading.Thread(target=self.actions.channels.routines.work,daemon=True).start()

    def request(self,*args,**kwargs):
        return self.actions.request(*args,**kwargs)

    def close(self):
        self.actions.stopped.set();self.actions.wake.set();self.actions.live.asked.set()
        self.worker.join(timeout=5);self.follower.join(timeout=5)
        self.actions.db.close()

def seed_channels_preview(office):
    """Fictional channels: a talk between people, a thread with answers and one still to read."""
    names={'default':'Steve','comercial':'Comercial'}
    def ask(action,actor=WORK_REVIEWER,role='operator',**kwargs):
        return office.request('office_channel_'+action,A,AA,actor_id=actor,role=role,**kwargs)
    def post(channel,actor,text,mentions=(),thread=None):
        body={'text':text,'mentions':list(mentions),'idempotency_key':str(uuid4()),**({'thread_id':thread} if thread else {})}
        return ask('post',actor,channel_id=channel,body=body,profile_names=names,
                   author_name='Marina · teste' if actor==WORK_REVIEWER else 'Operador de teste')['post_id']
    geral,marketing,_=[ask('create',body={'name':name,'idempotency_key':str(uuid4())})['channel_id'] for name in ('geral','marketing','vendas')]
    post(geral,WORK_REVIEWER,'Bom dia! A reunião de quinta passou para as 15h.')
    post(marketing,WORK_REVIEWER,'Subi as fotos novas da campanha de janeiro na pasta de sempre.')
    root=post(marketing,U,'Monte um resumo dos contatos da semana, por favor.',['comercial'])
    post(marketing,WORK_REVIEWER,'Se der, separe por origem também.',thread=root)
    post(marketing,WORK_REVIEWER,'Alguém revisa o texto do anúncio hoje?')
    routines=office.actions.channels.routines
    def routine(name,prompt,expression,profile):
        return ask('routine_create',U,channel_id=marketing,body={'profile_id':profile,'name':name,'prompt':prompt,'idempotency_key':str(uuid4()),
                   'schedule':{'expression':expression,'timezone':'America/Sao_Paulo'}})['routine_id']
    routine('Relatório da semana','Compare os contatos e o valor investido de cada campanha com a semana anterior. Diga o que mudou e sugira uma ação.','0 9 * * 1','comercial')
    routine('Menções à marca','Procure menções novas à marca e resuma. Falhe de propósito, para mostrar o aviso.','0 17 * * 1-5','default')
    ideas=routine('Ideias de pauta','Sugira três pautas para a próxima semana.','30 8 * * 5','comercial')
    ask('routine_update',U,channel_id=marketing,routine_id=ideas,body={'enabled':False,'idempotency_key':str(uuid4()),
        'revision':next(item['revision'] for item in ask('get',channel_id=marketing)['routines'] if item['id']==ideas)})
    for job in list(FixtureRoutines.jobs.values())[:2]:
        job['runs'].append(routines.result(job['prompt'],time.time()+.01))
    time.sleep(.05);routines.sync()
    report=ask('get',channel_id=marketing)['posts'][-1]['id']
    post(marketing,WORK_REVIEWER,'Ótimo! Férias foi a campanha das fotos novas?',thread=report)

def seed_work_preview(office, records=0):
    def create(collection, **body):
        operation = f'office_work_{collection}_create' if collection else 'office_work_create'
        return office.request(operation, A, AA, actor_id=U,
                              body={**body, 'idempotency_key': str(uuid4())})['item']

    project = create('projects', name='Lançamento · teste', status='active')
    channel = create('properties', name='Canal', type='select', options=['Site', 'E-mail', 'Social'])
    today = datetime.now(ZoneInfo('America/Sao_Paulo')).replace(hour=10, minute=0, second=0, microsecond=0)
    for index, (title, status, priority, tag) in enumerate((
        ('Alinhar pauta do lançamento', 'todo', 'high', 'Site'),
        ('Montar calendário de conteúdo', 'in_progress', 'normal', 'Social'),
        ('Revisar o e-mail de lançamento', 'waiting', 'urgent', 'E-mail'),
        ('Atualizar a página de ajuda', 'todo', 'low', 'Site'),
    )):
        create('', title=title, status=status, priority=priority, project_id=project['id'],
               due_at=(today + timedelta(days=index)).isoformat(), property_values={channel['id']: tag},
               description='Tarefa fictícia para avaliar as visualizações e o editor do Doers.')
    view = create('views', name='Por canal', layout='board', config={
        'group_by': channel['id'], 'visible_properties': ['title', 'status', 'assignee_profile_id', 'due_at'],
    })

    def page(title, parent_id=None):
        return office.request('office_work_workspace_pages_create', A, AA, actor_id=U, body={
            'title': title, 'parent_id': parent_id, 'idempotency_key': str(uuid4()),
        })['item']

    def preview_document(target, description, block):
        office.request('office_work_workspace_pages_update', A, AA, actor_id=U, page_id=target['id'], body={
            'expected_revision': target['revision'], 'idempotency_key': str(uuid4()),
            'document': {'type': 'doc', 'content': [
                {'type': 'paragraph', 'content': [{'type': 'text', 'text': description}]},
                block,
                {'type': 'paragraph'},
            ]},
        })

    def link_preview(target, linked_view, description, config=None):
        attrs = {'viewId': linked_view['id'], 'blockId': str(uuid4())}
        if config is not None:
            attrs['config'] = config
        preview_document(target, description, {'type': 'linkedWorkView', 'attrs': attrs})

    home = page('Início da equipe')
    office.request('office_work_workspace_library_home', A, AA, actor_id=U, body={'page_id': home['id']})
    projects_page = page('Projetos')
    launch = page('Lançamento', projects_page['id'])
    page('Checklist de publicação', launch['id'])
    link_preview(launch, view, 'Acompanhe as tarefas do lançamento por canal.')

    areas_page = page('Áreas')
    marketing = page('Marketing', areas_page['id'])
    preview_document(areas_page, 'Acompanhe os processos e materiais de cada área.', {
        'type': 'workspacePageLink', 'attrs': {'blockId': str(uuid4()), 'pageId': marketing['id']},
    })
    processes = page('Processos')
    columns = [
        {'id': str(uuid4()), 'name': 'Área', 'type': 'select', 'options': ['Marketing', 'Operações']},
        {'id': str(uuid4()), 'name': 'Estado', 'type': 'select', 'options': ['Rascunho', 'Em revisão', 'Ativo']},
        {'id': str(uuid4()), 'name': 'Responsável', 'type': 'text', 'options': []},
        {'id': str(uuid4()), 'name': 'Próxima revisão', 'type': 'date', 'options': []},
        {'id': str(uuid4()), 'name': 'Publicado', 'type': 'checkbox', 'options': []},
    ]
    area, state, owner, review, published = [column['id'] for column in columns]
    database = create('workspace_databases', name='Processos', properties=columns)

    def database_change(operation, **body):
        return office.request('office_work_workspace_databases_' + operation, A, AA, actor_id=U,
                              database_id=database['id'], body={**body, 'idempotency_key': str(uuid4())})['item']

    database_change('record_create', title='Publicar material de campanha', values={
        area: 'Marketing', state: 'Ativo', owner: 'Marina · teste', review: (today + timedelta(days=14)).date().isoformat(),
        published: True,
    }, document={'type': 'doc', 'content': [
        {'type': 'paragraph', 'content': [{'type': 'text', 'text': 'Revise o material, confirme os canais e acompanhe a publicação.'}]},
    ]})
    database_change('record_create', title='Conferir fechamento operacional', values={
        area: 'Operações', state: 'Em revisão', owner: 'Operador de teste',
        review: (today + timedelta(days=7)).date().isoformat(), published: False,
    })
    for number in range(records):
        database_change('record_create', title=f'Processo {number + 1:03}', values={
            area: ('Marketing', 'Operações')[number % 2], state: ('Rascunho', 'Em revisão', 'Ativo')[number % 3], owner: 'Pessoa de teste',
            review: (today + timedelta(days=number % 60)).date().isoformat(),
        })
    processes_view = database_change('view_create', name='Todos os processos', layout='table', config={
        'visible_properties': ['title', area, state, owner, review, published],
        'sort': [{'field': 'title', 'direction': 'asc'}],
    })
    link_preview(processes, processes_view, 'Catálogo de processos e suas revisões.')
    link_preview(marketing, processes_view, 'Processos da área de Marketing.', {
        'layout': 'board',
        'filters': [{'field': area, 'operator': 'equals', 'value': 'Marketing'}],
        'group_by': state, 'visible_properties': ['title', owner, review, published],
    })
    link_preview(home, processes_view, 'O que a equipe está fazendo agora.', {'layout': 'gallery'})
    link_preview(projects_page, processes_view, 'Processos de Operações para os projetos em andamento.', {
        'filters': [{'field': area, 'operator': 'equals', 'value': 'Operações'}],
    })


def seed_workspace_structure(office, manifest):
    def request(operation, **kwargs):
        return office.request(operation, A, AA, actor_id=U, **kwargs)
    return StructureFixture(manifest, request).seed()


def report_workspace_structure(report):
    print(f'Estrutura da demo: {report["pages"]} páginas, {report["databases"]} bases, 0 registros.', flush=True)
    for reason, count in report['gaps'].items():
        print(f'  {count} × {reason}', flush=True)


def main():
    parser = argparse.ArgumentParser(description='Inicia a fixture local e descartável do Doers.')
    parser.add_argument('--work-preview', action='store_true', help='Adiciona tarefas, bases e páginas fictícias para revisar o módulo Espaço de trabalho.')
    parser.add_argument('--viewer', action='store_true', help='A conta de teste só lê a Empresa A.')
    parser.add_argument('--records', type=int, default=0, help='Quantos registros a mais a base fictícia recebe.')
    parser.add_argument('--workspace-structure', metavar='ARQUIVO', type=Path,
                        help='Com --work-preview, abre a estrutura de um manifesto JSON local sem importar registros.')
    parser.add_argument('--workspace-state', metavar='DIRETÓRIO', type=Path,
                        help='Guarda as edições da demo de manifesto entre reinícios. Use um diretório novo na primeira abertura.')
    parser.add_argument('--port', type=int, default=PORT, help='Porta local da fixture.')
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error('Escolha uma porta entre 1 e 65535.')
    if args.workspace_structure is not None and not args.work_preview:
        parser.error('--workspace-structure precisa de --work-preview.')
    if args.workspace_state is not None and args.workspace_structure is None:
        parser.error('--workspace-state precisa de --workspace-structure.')
    manifest = None
    if args.workspace_structure is not None:
        try:
            manifest = read_manifest(args.workspace_structure)
        except ValueError as exc:
            parser.error(str(exc))
    with tempfile.TemporaryDirectory(prefix='doers-ui-fixture-') as tmp:
        bindings=[]
        for org,agent,label in [(A,AA,'Rotina exclusiva A'),(A,AB,'Rotina exclusiva Operações'),(B,BB,'Rotina exclusiva B')]:
            home=Path(tmp)/agent;(home/'cron').mkdir(parents=True)
            (home/'skills'/'meeting-prep').mkdir(parents=True)
            (home/'skills'/'meeting-prep'/'SKILL.md').write_text('---\nname: Preparação de reuniões\ndescription: Organiza contexto e decisões antes de um encontro.\ncategory: Operações\n---\n# Preparação de reuniões\n\nVisão simples do processo.\n\n## Etapas\n1. Consulte a agenda.\n2. Reúna **decisões anteriores**.\n3. Prepare a pauta.\n\n## Entregas\n- Pauta organizada\n- Pendências destacadas\n\n| Entrada | Saída |\n| --- | --- |\n| Agenda | Pauta |\n\n<script>window.fixtureUnsafe=true</script>\n')
            (home/'config.yaml').write_text('skills:\n  disabled: []\n')
            (home/'memories').mkdir()
            (home/'memories'/'MEMORY.md').write_text('Reuniões da equipe acontecem às segundas.\n§\nPrefira respostas curtas e objetivas.')
            (home/'memories'/'USER.md').write_text('Conta de teste para validação da plataforma.')
            (home/'cron'/'jobs.json').write_text(json.dumps({'jobs':[{'id':'fixture-'+agent,'name':label,'enabled':True,'state':'scheduled','schedule':{'kind':'cron','expr':'0 9 * * 1-5'},'last_status':'ok'}],'updated_at':datetime.now(timezone.utc).isoformat()}))
            bindings.append({'organization_id':org,'agent_id':agent,'hermes_home':str(home)})
        settings=Settings(mode='supabase',supabase_url=f'http://127.0.0.1:{args.port}',supabase_key='sb_publishable_fixture_only_not_real')
        app=FastAPI()
        @app.post('/auth/v1/token')
        async def login(request:Request):
            payload=await request.json()
            uid=next((uid for uid,u in USERS.items() if u['email']==payload.get('email')),None)
            if payload.get('grant_type')=='refresh_token' or request.query_params.get('grant_type')=='refresh_token':
                uid=next((uid for uid in USERS if payload.get('refresh_token')=='fixture-refresh-'+uid),None)
            elif not uid or hashlib.sha256(str(payload.get('password','')).encode()).hexdigest()!=PASSWORDS[uid]:uid=None
            if not uid:return JSONResponse({'error':'invalid_grant','error_description':'Invalid fixture credentials'},status_code=400)
            return {'access_token':TOKENS[uid],'token_type':'bearer','expires_in':3600,'expires_at':int(time.time())+3600,'refresh_token':'fixture-refresh-'+uid,'user':USERS[uid]}
        @app.post('/auth/v1/signup')
        async def signup(request:Request):
            payload=await request.json();email=str(payload.get('email','')).lower();data=payload.get('data') or {}
            if any(u['email']==email for u in USERS.values()):return JSONResponse({'code':'user_already_exists','message':'Fixture account exists'},status_code=422)
            # Same question as hook_invited_signup: an open invite for this e-mail and the proof of the link.
            if not any(i['email']==email and hashlib.sha256(i['token'].encode()).hexdigest()==data.get('invite_proof') for i in INVITES):
                return JSONResponse({'code':'hook_refused','message':'Signup requires an open invite'},status_code=403)
            uid=str(uuid4());USERS[uid]={'id':uid,'email':email,'aud':'authenticated','role':'authenticated','is_anonymous':False,'user_metadata':data}
            PASSWORDS[uid]=hashlib.sha256(str(payload.get('password','')).encode()).hexdigest();TOKENS[uid]=jwt(uid)
            return {'access_token':TOKENS[uid],'token_type':'bearer','expires_in':3600,'expires_at':int(time.time())+3600,'refresh_token':'fixture-refresh-'+uid,'user':USERS[uid]}
        @app.get('/auth/v1/user')
        def auth_user(request:Request):
            uid=identity(request.headers)
            return USERS[uid] if uid else JSONResponse({'message':'Invalid fixture token'},status_code=401)
        @app.post('/auth/v1/recover')
        async def recover(request:Request):
            payload=await request.json()
            # No delivery, account lookup or real email side effect in this fixture.
            if payload.get('email')=='rate-limit@example.test':
                return JSONResponse({'code':'over_email_send_rate_limit','message':'Fixture rate limit'},status_code=429)
            return {}
        @app.put('/auth/v1/user')
        async def update_user(request:Request):
            uid=identity(request.headers)
            if not uid:return JSONResponse({'code':'session_not_found','message':'Invalid fixture session'},status_code=401)
            payload=await request.json();password=payload.get('password')
            if password is None and isinstance(payload.get('data'),dict):
                USERS[uid]['user_metadata']={**USERS[uid].get('user_metadata',{}),**payload['data']}
                return USERS[uid]
            if not isinstance(password,str) or len(password)<8:
                return JSONResponse({'code':'weak_password','message':'Fixture password too short'},status_code=422)
            fingerprint=hashlib.sha256(password.encode()).hexdigest()
            if fingerprint==PASSWORDS[uid]:
                return JSONResponse({'code':'same_password','message':'Fixture password unchanged'},status_code=422)
            PASSWORDS[uid]=fingerprint
            return USERS[uid]
        @app.get('/test-inbox',response_class=HTMLResponse)
        def test_inbox():
            params={'access_token':TOKENS[U],'refresh_token':'fixture-refresh-'+U,
                    'expires_in':'3600','expires_at':str(int(time.time())+3600),'token_type':'bearer','type':'recovery'}
            from urllib.parse import urlencode
            valid='/#'+urlencode(params)
            invite='/#'+urlencode(dict(params,type='invite'))
            expired_invite='/#error=access_denied&error_code=otp_expired&error_description=Expired+fixture+invite&type=invite'
            expired='/#access_token=fixture-expired-token&refresh_token=fixture-expired-refresh&expires_in=3600&token_type=bearer&type=recovery'
            denied='/#error=access_denied&error_code=otp_expired&error_description=Expired+fixture+link&type=recovery'
            return '<!doctype html><html lang="pt-BR"><meta charset="utf-8"><title>Caixa de teste · Doers</title><body style="font:16px system-ui;max-width:640px;margin:60px auto;padding:20px"><h1>Convite e recuperação fictícios</h1><p>Ambiente local de QA. Nenhum e-mail é enviado. Estes links e contas não existem no Supabase real.</p><ol><li><a href="'+html.escape(invite,quote=True)+'">Abrir convite válido fictício</a></li><li><a href="'+html.escape(expired_invite,quote=True)+'">Abrir convite expirado fictício</a></li><li><a href="'+html.escape(valid,quote=True)+'">Abrir link válido de recuperação fictícia</a></li><li><a href="'+html.escape(expired,quote=True)+'">Abrir link expirado fictício</a></li><li><a href="'+html.escape(denied,quote=True)+'">Abrir retorno de erro fictício</a></li></ol><p>Conta de teste: operator@example.test. Senha inicial: Fixture-Only-123. Uma troca afeta apenas este processo temporário; nenhum valor novo é exibido ou salvo em arquivo.</p><a href="/">Voltar ao painel de teste</a></body></html>'
        @app.post('/auth/v1/logout')
        def logout():return {}
        database = None
        if args.workspace_state is not None:
            def seed_database(path):
                office = FixtureOfficeActions(bindings, path)
                try:
                    return seed_workspace_structure(office, manifest)
                finally:
                    office.close()

            try:
                database, report = prepare_state(args.workspace_state, manifest, seed_database)
            except ValueError as exc:
                parser.error(str(exc))
            if report is None:
                print('Estado salvo da demo retomado.', flush=True)
            else:
                report_workspace_structure(report)
        fixture_office=FixtureOfficeActions(bindings, database)
        class FixtureProvider:
            def request(self, operation, organization_id, agent_id, **kwargs):
                pid=kwargs.get('profile_id','default')
                listed={'effort':'high','model_scope':'profile','models':[{'id':m,'name':m} for m in ('fixture-model-'+pid,'fixture-model-rapido','fixture-model-forte')]} if operation=='models' else {}
                return listed|{'enabled':True,'profile_id':pid,'connection':{'provider':'openai-codex','method':'subscription','model':'fixture-model-'+pid,'status':'authenticated' if pid=='default' else 'inherited_pending','credential_scope':'own' if pid=='default' else 'inherited','inheritance_status':'none' if pid=='default' else 'pending','inference_verified':False,'requires_new_session':False},'capabilities':{'subscription':False,'api_key':False}}
        fixture_bindings=HermesBindings(entries=bindings)
        fixture_bindings._providers={(e['organization_id'],e['agent_id']):FixtureProvider() for e in bindings}
        app.mount('/',create_app(settings=settings,gateway=SupabaseGateway(settings,transport=httpx.MockTransport(upstream)),bindings=fixture_bindings,operations=FixtureOperations(bindings),office_operations=fixture_office))
        try:
            if manifest is not None and database is None:
                try:
                    report = seed_workspace_structure(fixture_office, manifest)
                except ValueError as exc:
                    parser.error(str(exc))
                report_workspace_structure(report)
            elif args.work_preview and manifest is None:
                seed_work_preview(fixture_office, args.records)
                seed_channels_preview(fixture_office)
            if args.viewer:
                MEMBERS[0]['role'] = 'viewer'
            uvicorn.run(app,host='127.0.0.1',port=args.port,access_log=False)
        finally:
            fixture_office.close()
if __name__=='__main__':main()
