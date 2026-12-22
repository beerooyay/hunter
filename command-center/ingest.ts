import { createRemoteJWKSet, jwtVerify } from "npm:jose@6.1.0";
const issuer="https://token.actions.githubusercontent.com";
const jwks=createRemoteJWKSet(new URL(issuer+"/.well-known/jwks"));
const api=Deno.env.get("SUPABASE_URL")!;
const key=Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!;
const integer=(x:unknown)=>Number.isSafeInteger(x)&&Number(x)>=0;
const finite=(x:unknown)=>typeof x==="number"&&Number.isFinite(x)&&x>=0;
function reply(code:number){return new Response(null,{status:code});}
Deno.serve(async req=>{
  if(req.method!=="POST")return reply(405);
  try {
    const token=req.headers.get("Authorization")?.match(/^Bearer (\S+)$/)?.[1];
    if(!token)return reply(401);
    const {payload:q}=await jwtVerify(token,jwks,{issuer,audience:"mech-telemetry",algorithms:["RS256"]});
    if(q.repository!=="beerooyay/hunter"||q.repository_id!=="1440360404"||q.ref!=="refs/heads/research/mech-command-center"||q.workflow_ref!=="beerooyay/hunter/.github/workflows/mech-telemetry.yml@refs/heads/research/mech-command-center")return reply(403);
    const bytes=await req.arrayBuffer();if(bytes.byteLength>2_000_000)return reply(413);
    const x=JSON.parse(new TextDecoder().decode(bytes));
    if(x.run_id!==q.run_id||String(x.attempt)!==String(q.run_attempt)||!/^\d{1,3}$/.test(x.shard)||!integer(x.seq)||!finite(x.elapsed_s)||!Array.isArray(x.lanes)||x.lanes.length>8||!Array.isArray(x.pending)||x.pending.length>1000||!Array.isArray(x.verified)||x.verified.length>5000||!["search","finished","stopped"].includes(x.phase)||typeof x.finished!=="boolean")return reply(400);
    for(const l of x.lanes){
      if(typeof l.lane!=="string"||l.lane.length>64||![l.tested,l.completed,l.prps,l.high38].every(integer)||![l.best,l.cpu_s,l.modeled_mass,l.screened].every(v=>v===null||finite(v)))return reply(400);
    }
    const convert=(h:any,status:string)=>{
      if(h.status!==status||!/^\d{1,1000}$/.test(h.m)||![h.p,h.d,h.left,h.right,h.gap].every(integer)||h.left+h.right!==h.gap||!finite(h.merit))throw Error("invalid candidate");
      return {p:h.p,d:h.d,m:h.m,left_offset:h.left,right_offset:h.right,gap:h.gap,merit:h.merit,run_id:x.run_id,shard:x.shard};
    };
    const rows=x.verified.map((h:any)=>convert(h,"verified")),pending=x.pending.map((h:any)=>convert(h,"pending"));
    async function upsert(table:string,body:unknown,conflict:string){
      const r=await fetch(api+"/rest/v1/"+table+"?on_conflict="+conflict,{method:"POST",headers:{apikey:key,Authorization:"Bearer "+key,"Content-Type":"application/json",Prefer:"resolution=ignore-duplicates,return=minimal"},body:JSON.stringify(body)});
      if(!r.ok)throw Error("database");
    }
    if(pending.length)await upsert("mech_candidates",pending,"p,d,m,left_offset,right_offset");
    if(rows.length)await upsert("mech_verified",rows,"p,d,m,left_offset,right_offset");
    await upsert("mech_snapshots",{run_id:x.run_id,attempt:Number(x.attempt),shard:x.shard,seq:x.seq,elapsed_s:x.elapsed_s,phase:x.phase,finished:x.finished,lanes:x.lanes},"run_id,attempt,shard,seq");
    return reply(204);
  }catch(e){console.error("ingest rejected",e instanceof Error?e.name:"error");return reply(400);}
});
