const ORIGIN='https://mech-command-center.vercel.app';
const PROJECT='https://erlgyljfsnemmwqkidwx.supabase.co';
const PUBLISHABLE='sb_publishable_kclk5NR3V2_1k4Ugf02Vig_ny6H-Z1s';
const REPO='beerooyay/hunter';
const GITHUB='https://api.github.com/repos/'+REPO;
const reply=(body,status=200)=>Response.json(body,{status,headers:{'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'}});
const live=new Set(['in_progress','queued','pending','waiting','requested']);
async function authorized(request){
 const bearer=request.headers.get('authorization');
 if(!bearer || !/^Bearer [A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/.test(bearer))return false;
 const headers={apikey:PUBLISHABLE,Authorization:bearer};
 const user=await fetch(PROJECT+'/auth/v1/user',{headers,redirect:'error',signal:AbortSignal.timeout(8000)});
 if(!user.ok)return false;
 const identity=await user.json();
 if(typeof identity.id!=='string'||identity.role!=='authenticated'||!identity.email_confirmed_at)return false;
 const member=await fetch(PROJECT+'/rest/v1/mech_dashboard_members?select=user_id&user_id=eq.'+encodeURIComponent(identity.id)+'&limit=1',{headers,redirect:'error',signal:AbortSignal.timeout(8000)});
 if(!member.ok)return false;
 const rows=await member.json();return Array.isArray(rows)&&rows.length===1&&rows[0].user_id===identity.id;
}
async function github(path,token,method='GET'){
 return fetch(GITHUB+path,{method,headers:{Accept:'application/vnd.github+json',Authorization:'Bearer '+token,'X-GitHub-Api-Version':'2026-03-10','User-Agent':'mech-command-center'},redirect:'error',signal:AbortSignal.timeout(10000)});
}
export async function GET(request){
 try{if(!await authorized(request))return reply({error:'not authorized'},401);
 return reply({stop_configured:Boolean(process.env.MECH_GITHUB_TOKEN),launch_configured:false});
 }catch{return reply({error:'authorization unavailable'},503)}
}
export async function POST(request){
 if(request.headers.get('origin')!==ORIGIN)return reply({error:'invalid origin'},403);
 if(!request.headers.get('content-type')?.startsWith('application/json'))return reply({error:'invalid content type'},415);
 try{
  if(!await authorized(request))return reply({error:'not authorized'},401);
  const token=process.env.MECH_GITHUB_TOKEN;if(!token)return reply({error:'github control is not configured'},503);
  const raw=await request.text();if(raw.length>1024)return reply({error:'invalid request'},413);
  let body;try{body=JSON.parse(raw)}catch{return reply({error:'invalid request'},400)}
  if(body?.action!=='cancel'||typeof body.run_id!=='string'||!/^\d{1,20}$/.test(body.run_id)||body.confirmation!==body.run_id)return reply({error:'invalid cancellation request'},400);
  const path='/actions/runs/'+body.run_id;
  const current=await github(path,token);
  if(!current.ok)return reply({error:'github could not verify the run'},502);
  const run=await current.json();
  if(String(run.id)!==body.run_id||run.repository?.full_name?.toLowerCase()!==REPO||!live.has(run.status))return reply({error:'run is not active or is not part of hunter'},409);
  const cancelled=await github(path+'/cancel',token,'POST');
  if(cancelled.status===202)return reply({status:'cancellation requested'},202);
  if(cancelled.status===409)return reply({error:'run is no longer cancellable'},409);
  return reply({error:'github rejected cancellation; check token permissions'},502);
 }catch{return reply({error:'control request failed'},503)}
}
