// Test-only bridge: runs SQL against PostgreSQL compiled to WebAssembly.
// Runtime/deployment never imports this worker.
import readline from 'node:readline';
const {PGlite}=await import(process.env.PGLITE_MODULE);
const pg=new PGlite();
await pg.waitReady;
const rl=readline.createInterface({input:process.stdin,crlfDelay:Infinity});
const decode=v=>v&&typeof v==='object'&&v.__bytes?Uint8Array.from(Buffer.from(v.__bytes,'base64')):v;
const replacer=(k,v)=>typeof v==='bigint'?v.toString():v instanceof Uint8Array?{__bytes:Buffer.from(v).toString('base64')}:v;
for await(const line of rl){
 try{
  const r=JSON.parse(line);
  if(r.close){await pg.close();process.stdout.write('{"ok":true}\n');rl.close();process.stdin.pause();break;}
  const result=await pg.query(r.sql,(r.params||[]).map(decode));
  process.stdout.write(JSON.stringify({ok:true,rows:result.rows,fields:result.fields},replacer)+'\n');
 }catch(e){process.stdout.write(JSON.stringify({ok:false,error:String(e.message||e),code:e.code})+'\n')}
}
