#!/usr/bin/env python3
import json,math,sys,subprocess,fcntl,time
from datetime import datetime,timezone,timedelta
from difflib import SequenceMatcher

SYSTEM_VERSION="3.0"
VERSION_CHANGELOG={
 "2.4":"Batch files, performance boost",
 "3.0":"Time-based tiers, 40-min decay, auto-archive"
}

class Memory:
 def __init__(self,file="mem.json"):
  self.file=file
  self.lock_file=file+".lock"
  try:
   with self._lock():
    with open(file,'r')as f:self.data=json.load(f)
  except:
   self.data={
    "head":None,
    "foundation":{},
    "tail":[],
    "recent_old_head":None,
    "system_version":"2.4"
   }
  
  old_ver=self.data.get("system_version","2.4")
  if old_ver!=SYSTEM_VERSION:
   changes=VERSION_CHANGELOG.get(SYSTEM_VERSION,"Code updates")
   print(f"\n⚠️  Code v{old_ver} → v{SYSTEM_VERSION}: {changes}")
   self.data["system_version"]=SYSTEM_VERSION
   self.save()
  
  self.auto_archive()
 
 def _lock(self):
  class FileLock:
   def __init__(self,lockfile):
    self.lockfile=lockfile
    self.handle=None
   def __enter__(self):
    self.handle=open(self.lockfile,'w')
    timeout=5;start=time.time()
    while time.time()-start<timeout:
     try:
      fcntl.flock(self.handle.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
      return self
     except IOError:time.sleep(0.1)
    raise TimeoutError("Lock timeout")
   def __exit__(self,*args):
    if self.handle:
     fcntl.flock(self.handle.fileno(),fcntl.LOCK_UN)
     self.handle.close()
  return FileLock(self.lock_file)
 
 def save(self):
  with self._lock():
   with open(self.file,'w')as f:json.dump(self.data,f,indent=2)
 
 def _age_minutes(self,timestamp):
  updated=datetime.fromisoformat(timestamp)
  return (datetime.now(timezone.utc)-updated).total_seconds()/60
 
 def _calculate_priority(self,age_minutes):
  if age_minutes<10:
   return 1.0
  elif age_minutes<40:
   return math.exp(-math.log(2)*age_minutes/10)
  else:
   return 0.1
 
 def auto_archive(self):
  now=datetime.now(timezone.utc)
  archived=[]
  
  for id,section in self.data["foundation"].items():
   age=self._age_minutes(section["updated"])
   current_tier=section.get("tier","hot")
   
   if age>40 and current_tier=="hot":
    section["tier"]="archive"
    archived.append((id,section))
  
  if archived:
   self._regen_recent_old_head(archived)
   self.save()
   print(f"\n📦 Auto-archived {len(archived)} sections (idle >40min)")
 
 def _regen_recent_old_head(self,archived_sections):
  if not archived_sections:return
  
  ctx="\n\n".join([f"{s['title']}\n{s['content']}"for _,s in archived_sections])
  prompt=f"Summarize these recently completed features in 100 words:\n\n{ctx}"
  
  try:
   res=subprocess.run(["ollama","run","qwen2.5:3b",prompt],
                      capture_output=True,text=True,timeout=60)
   if res.returncode==0:
    summary=res.stdout.strip()
    self.data["recent_old_head"]={
     "summary":summary,
     "count":len(archived_sections),
     "updated":datetime.now(timezone.utc).isoformat()
    }
    print(f"✓ RECENT-OLD-HEAD updated ({len(summary.split())}w)")
  except:
   print("⚠️  Could not generate RECENT-OLD-HEAD")
 
 def add(self,id,title,content,auto_update_head=True):
  words=len(content.split())
  if words>200:print(f"✗ Too long: {words}w");return False
  if words<30:
   print(f"⚠️  Only {words}w. Continue? (y/n): ",end="")
   if input().lower()!='y':return False
  
  self.data["foundation"][id]={
   "title":title,
   "content":content,
   "words":words,
   "tier":"hot",
   "updated":datetime.now(timezone.utc).isoformat()
  }
  self.save()
  print(f"✓ Added '{id}' ({words}w) [HOT tier]")
  
  self.auto_archive()
  
  if auto_update_head:
   print(f"\n🔄 Auto-updating HEAD...")
   self._auto_regen_head()
  return True
 
 def _auto_regen_head(self):
  hot_sections=[s for s in self.data["foundation"].values() 
                if s.get("tier")=="hot"]
  
  if not hot_sections:
   print("⚠️  No HOT sections for HEAD")
   return
  
  ctx="\n\n".join([f"{s['title']}\n{s['content']}"for s in hot_sections])
  prompt=f"Compress into 50 words:\n\n{ctx}"
  
  try:
   res=subprocess.run(["ollama","run","qwen2.5:3b",prompt],
                      capture_output=True,text=True,timeout=60)
   if res.returncode==0:
    summary=res.stdout.strip()
    words=len(summary.split())
    if words<=50:
     cv=self.data.get("head",{}).get("version",0)
     self.data["head"]={
      "version":cv+1,
      "summary":summary,
      "words":words,
      "updated":datetime.now(timezone.utc).isoformat()
     }
     self.save()
     print(f"✓ HEAD v{cv+1} ({words}w)")
    else:
     print(f"⚠️  Generated {words}w, skipping")
  except Exception as e:
   print(f"⚠️  HEAD update failed: {e}")
 
 def add_tail(self,type,text,priority=0.5):
  words=len(text.split())
  if words>12:print(f"✗ Too long: {words}w");return
  if words<3:print(f"⚠️  Too short");return
  self.data["tail"].append({"type":type,"text":text,"priority":priority,"since":datetime.now(timezone.utc).isoformat()})
  if len(self.data["tail"])>5:self.data["tail"]=sorted(self.data["tail"],key=lambda x:x["priority"],reverse=True)[:5]
  self.save();print(f"✓ TAIL: {type.upper()} - '{text}' (p{priority})")
 
 def status(self):
  print("\n"+"="*60)
  print(f"SYSTEM v{SYSTEM_VERSION} | HOT > WARM > ARCHIVE")
  print("="*60)
  
  if self.data.get("head"):
   h=self.data["head"]
   print(f"\n🎯 HEAD v{h.get('version',1)} ({h['words']}/50w)")
   print(f"   {h['summary']}")
  
  print(f"\n🏷️  TAIL: {len(self.data.get('tail',[]))}/5")
  for t in self.data.get("tail",[])[:5]:
   age=self._age_minutes(t["since"])
   print(f"   🟡 {t['type'].upper()}: {t['text']} ({age:.0f}m ago)")
  
  if self.data.get("recent_old_head"):
   roh=self.data["recent_old_head"]
   print(f"\n📦 RECENT-OLD-HEAD ({roh['count']} features archived)")
   print(f"   {roh['summary'][:100]}...")
  
  hot=[k for k,v in self.data["foundation"].items() if v.get("tier")=="hot"]
  archive=[k for k,v in self.data["foundation"].items() if v.get("tier")=="archive"]
  
  print(f"\n🔥 HOT TIER: {len(hot)} sections")
  for id in hot:
   s=self.data["foundation"][id]
   age=self._age_minutes(s["updated"])
   prio=self._calculate_priority(age)
   print(f"   {id}: {s['words']}w, {age:.0f}m ago (p{prio:.2f})")
  
  print(f"\n📦 ARCHIVE TIER: {len(archive)} sections")
  for id in archive[:5]:
   s=self.data["foundation"][id]
   age=self._age_minutes(s["updated"])
   print(f"   {id}: {s['words']}w, {age:.0f}m ago")
  
  if len(archive)>5:
   print(f"   ... and {len(archive)-5} more")
 
 def query(self,q):
  """Query with tiered retrieval"""
  print("\n"+"="*60)
  print("CONTEXT FOR QWEN")
  print("="*60)
  
  c=""
  if self.data.get("head"):
   c+=f"HEAD:\n{self.data['head']['summary']}\n\n"
   print(f"\n🎯 HEAD v{self.data['head'].get('version',1)}:")
   print(f"{self.data['head']['summary']}")
  
  if self.data.get("tail"):
   t="\n".join([f"  {i['type'].upper()}: {i['text']}"for i in self.data["tail"][:3]])
   c+=f"TAIL:\n{t}\n\n"
   print(f"\n🏷️ TAIL:\n{t}")
  
  hot_sections=[s for s in self.data["foundation"].values() if s.get("tier")=="hot"]
  c+="\nFOUNDATION (HOT):\n"
  print("\n📚 FOUNDATION (HOT):")
  for s in hot_sections[:3]:
   c+=f"\n{s['title']}\n{s['content']}\n"
   print(f"\n📄 {s['title']} ({s['words']}w)")
   print(f"{s['content']}")
  
  if self.data.get("recent_old_head"):
   c+=f"\nRECENT SESSION:\n{self.data['recent_old_head']['summary']}\n"
   print(f"\n📦 RECENT SESSION:")
   print(self.data['recent_old_head']['summary'])
  
  c+=f"\nQUESTION: {q}\n"
  print("\n"+"="*60)
  print("QWEN 3B...")
  print("="*60)
  
  try:
   result=subprocess.run(["ollama","run","qwen2.5:3b",c],
                        capture_output=True,text=True,timeout=60)
   if result.returncode==0:
    print(result.stdout)
   else:
    print("✗ Ollama error")
  except:
   print("✗ Ollama unavailable")

if __name__=="__main__":
 mem=Memory()
 if len(sys.argv)<2:
  print("Commands: add | add-tail | status | query")
  sys.exit(0)
 cmd=sys.argv[1]
 if cmd=="add"and len(sys.argv)>=5:
  mem.add(sys.argv[2],sys.argv[3],sys.argv[4])
 elif cmd=="add-tail"and len(sys.argv)>=4:
  mem.add_tail(sys.argv[2],sys.argv[3],float(sys.argv[4])if len(sys.argv)>4 else 0.5)
 elif cmd=="status":
  mem.status()
 elif cmd=="query"and len(sys.argv)>=3:
  mem.query(" ".join(sys.argv[2:]))
 else:
  print("Unknown command")
