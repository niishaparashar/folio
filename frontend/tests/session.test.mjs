import { createServer as createHttp } from 'node:http'
import assert from 'node:assert/strict'
import { createServer } from 'vite'
import { fileURLToPath } from 'node:url'
const root = fileURLToPath(new URL('..', import.meta.url))

const requests=[]
let refreshes=0
let logoutTokens=[]
let gate
const http=createHttp(async (req,res)=>{
 const chunks=[]
 for await(const chunk of req) chunks.push(chunk)
 const data=chunks.length?JSON.parse(Buffer.concat(chunks).toString()):{}
 requests.push([req.url,req.headers.authorization,data])
 res.setHeader('Content-Type','application/json')
 if (req.url.includes('/token/refresh/')) {
   refreshes++
   if (gate) await gate
   return res.end(JSON.stringify({access:'new'+refreshes, refresh:'r'+refreshes}))
 }
 if (req.url.includes('/logout/')) {logoutTokens.push(data.refresh);res.statusCode=204;return res.end()}
 if (req.url.includes('/login/')) {res.statusCode=401;return res.end(JSON.stringify({detail:'Incorrect email or password'}))}
 if (req.headers.authorization === 'Bearer old') {res.statusCode=401;return res.end(JSON.stringify({detail:'expired'}))}
 return res.end(JSON.stringify({count:0,results:[]}))
})
await new Promise(resolve=>http.listen(0,'127.0.0.1',resolve))
const url='http://127.0.0.1:'+http.address().port
for (const s of ['AUTH','POST','COMMENT','AI']) process.env['VITE_'+s+'_URL']=url
const map=new Map()
globalThis.window={localStorage:{getItem:k=>map.get(k)??null,setItem:(k,v)=>map.set(k,v),removeItem:k=>map.delete(k)},addEventListener(){}}
Object.defineProperty(globalThis, "localStorage", { value: globalThis.window.localStorage, configurable: true })
const vite=await createServer({root, configFile:false, optimizeDeps:{noDiscovery:true},server:{middlewareMode:true,watch:null},appType:'custom'})
try {
 const {getSession,startSession}=await vite.ssrLoadModule('/src/api/session.js')
 const {postAPI,authAPI,endSession}=await vite.ssrLoadModule('/src/api/axios.js')
 startSession({id:1,username:'one'},'old','oldr')
 await Promise.all([postAPI.getPosts({page:1}),postAPI.getPost(2),postAPI.getPostsByAuthor('one')])
 assert.equal(refreshes,1)
 assert.equal(getSession().access,'new1')
 assert.equal(getSession().refresh,'r1')
 assert.ok(requests.some(x=>x[0].includes('/api/posts/?page=1')))
 await assert.rejects(authAPI.login({email:'bad',password:'bad'}))
 assert.equal(refreshes,1)
 await endSession()
 assert.equal(getSession(),null)
 assert.deepEqual(logoutTokens,['r1'])
 startSession({id:1,username:'one'},'old','oldr2')
 let release
 gate=new Promise(resolve=>{release=resolve})
 const pending=postAPI.getPosts()
 while(refreshes<2) await new Promise(resolve=>setTimeout(resolve,5))
 const logout=endSession()
 startSession({id:2,username:'two'},'fresh2','freshR2')
 release()
 await logout
 await assert.rejects(pending)
 assert.equal(getSession().user.id,2)
 assert.equal(getSession().access,'fresh2')
 assert.ok(logoutTokens.includes('r2'))
 const { draftKey, writeEditorBackup, readDraftBackup, clearDraftCopies, stampDraft } = await vite.ssrLoadModule('/src/api/draftStorage.js')
 const key=draftKey(2,'new')
 const saved=stampDraft({title:'Draft',content:'local',tags:'python',pending:true,draftId:99})
 assert.equal(writeEditorBackup(2,key,saved),true)
 assert.equal(readDraftBackup(draftKey(2,'draft:99')).content,'local')
 assert.equal(readDraftBackup(draftKey(1,'draft:99')),null)
 clearDraftCopies(2,99)
 assert.equal(readDraftBackup(key),null)
 console.log('PASS account-scoped draft recovery copies')
 console.log('PASS same-origin base override, single-flight JWT rotation, failed login does not refresh, logout revocation, late refresh cannot replace new session')
} finally {await vite.close();await new Promise(resolve=>http.close(resolve))}
