import {it,expect,vi} from 'vitest';
import {Studio,duration,status} from './studio';
import {Dashboard} from './dashboard';
it('shows elapsed minutes and actual agent state only',()=>{
 expect(duration(300)).toBe('05:00');
 expect(status('speaking')).toBe('speaking');
 expect(status('connected')).toBe('waiting');
});
it('stops a pending session and releases controls',()=>{
 const ui=new Studio();ui.busy.set(true);ui.end();
 expect(ui.busy()).toBe(false);expect(ui.connection()).toBe('Disconnected');
});
it('defaults to English and exposes Sinhala selection state',()=>{
 const ui=new Studio();
 expect(ui.language()).toBe('en');
 ui.language.set('si');
 expect(ui.language()).toBe('si');
});
it('formats missing dashboard values as unavailable and never creates fake rows',async()=>{
 const original=globalThis.fetch;
 globalThis.fetch=vi.fn().mockResolvedValue(new Response('{}',{status:401}));
 try{
  const ui=new Dashboard();
  expect(ui.display(null)).toBe('—');
  expect(ui.items()).toEqual([]);
  await Promise.resolve();
 }finally{globalThis.fetch=original;}
});
it('reports a denied mic without requesting a token',async()=>{
 vi.stubGlobal('navigator',{mediaDevices:{getUserMedia:async()=>{throw new DOMException('Denied','NotAllowedError')}}});
 const fetch=vi.fn();vi.stubGlobal('fetch',fetch);
 try{const ui=new Studio();await ui.start();expect(ui.mic()).toBe('Denied');expect(fetch).not.toHaveBeenCalled();}
 finally{vi.unstubAllGlobals();}
});
