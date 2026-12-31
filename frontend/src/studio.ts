import {Component,signal,computed,OnDestroy} from '@angular/core';
import {Room, RoomEvent, Track, ParticipantKind, RemoteParticipant} from 'livekit-client';

export function duration(seconds:number){
  return [Math.floor(seconds/60),seconds%60].map(n=>String(n).padStart(2,'0')).join(':');
}
export function status(value:string){
  return ['listening','thinking','speaking','initializing'].includes(value)?value:'waiting';
}
type Line={id:string,who:string,text:string};
@Component({selector:'voice-app',standalone:true,templateUrl:'./studio.html'})
export class Studio implements OnDestroy {
  snapshot=signal(false);
  language=signal<'en'|'si'>('en');
  connection=signal('Disconnected');
  mic=signal('Not requested');
  muted=signal(false);
  state=signal('idle');
  error=signal('');
  elapsed=signal(0);
  clock=computed(()=>duration(this.elapsed()));
  activity=signal(0);
  lines=signal<Line[]>([]);
  busy=signal(false);
  connected=signal(false);
  room?:Room;
  private timer?:number;
  private audio=new Set<HTMLMediaElement>();
  private controller?:AbortController;
  private agent?:string;

  update(segments:{id:string,text:string}[],id:string){
    const who=id===this.room?.localParticipant.identity?'You':'Receptionist';
    for(const segment of segments){
      const key=id+':'+segment.id;
      this.lines.update(rows=>[...rows.filter(row=>row.id!==key),{id:key,who,text:segment.text}]);
    }
    requestAnimationFrame(()=>{const panel=document.querySelector('.lines');if(panel)panel.scrollTop=panel.scrollHeight;});
  }

  async start(){
    if(this.busy())return;
    this.busy.set(true);this.error.set('');this.lines.set([]);this.elapsed.set(0);
    this.connection.set('Requesting microphone');
    const room=this.room=new Room({reconnectPolicy:{nextRetryDelayInMs:()=>null}});
    this.controller=new AbortController();
    const current=()=>this.room===room;
    const fail=(message:string)=>{if(current()){this.error.set(message);this.end();}};
    const sync=(p:RemoteParticipant)=>{
      if(!current()||p.kind!==ParticipantKind.AGENT)return;
      this.agent=p.identity;
      this.state.set(status(p.attributes['lk.agent.state']));
    };
    room.registerTextStreamHandler('lk.transcription',async (reader,participant)=>{
      const id=reader.info.attributes?.['lk.segment_id']??reader.info.id;
      let text='';
      for await(const chunk of reader){
        if(!current())return;
        text+=chunk;
        this.update([{id,text}],participant.identity);
      }
    });
    room.on(RoomEvent.ParticipantConnected,sync)
      .on(RoomEvent.ParticipantAttributesChanged,(_,p)=>{if(p instanceof RemoteParticipant)sync(p);})
      .on(RoomEvent.ParticipantDisconnected,p=>{if(p.identity===this.agent)fail('Receptionist disconnected. Check worker events.');})
      .on(RoomEvent.TrackSubscribed,track=>{
        if(!current()||track.kind!==Track.Kind.Audio)return;
        const audio=track.attach();this.audio.add(audio);
        audio.play().catch(()=>fail('Playback blocked. Allow audio in this browser.'));
      })
      .on(RoomEvent.TrackUnsubscribed,t=>t.detach().forEach(a=>{a.pause();a.remove();this.audio.delete(a);}))
      .on(RoomEvent.Disconnected,()=>fail('Connection closed. Check your network and worker.'));
    try{
      const stream=await navigator.mediaDevices.getUserMedia({audio:true});
      stream.getTracks().forEach(t=>t.stop());
      if(!current())return;
      this.mic.set('Granted');this.connection.set('Connecting');
      await room.startAudio();
      const res=await fetch('http://127.0.0.1:8080/api/v1/voice/session',{method:'POST',headers:{'X-Receptionist':'browser','X-Receptionist-Language':this.language()},signal:AbortSignal.any([this.controller.signal,AbortSignal.timeout(8000)])});
      if(!res.ok)return fail(res.status===403?'Voice test disabled. Check local authorization and model settings.':'Session unavailable. Check the local API and test permit.');
      const {url,token,mode}=await res.json();
      this.snapshot.set(mode==='snapshot');
      if(!current())return;
      await room.connect(url,token,{maxRetries:0});
      if(!current()){await room.disconnect();return;}
      room.remoteParticipants.forEach(sync);
      if(!this.agent)this.state.set('waiting');
      await room.localParticipant.setMicrophoneEnabled(true);
      if(!current()){await room.disconnect();return;}
      this.connected.set(true);this.connection.set('Connected');
      const start=performance.now();
      this.timer=window.setInterval(()=>{
        const seconds=Math.floor((performance.now()-start)/1000);
        this.elapsed.set(seconds);
        this.activity.set(Math.min(1,Math.max(room.localParticipant.audioLevel,...Array.from(room.remoteParticipants.values(),p=>p.audioLevel))*3));
        if(seconds>=300)this.end();
        else if(seconds>=40&&!this.agent)fail('No agent joined. Check worker registration.');
      },120);
    }catch(e){
      if(!current())return;
      if(e instanceof DOMException&&e.name==='NotAllowedError'){this.mic.set('Denied');fail('Allow microphone access in site settings.');}
      else fail('Unable to start. Check microphone, backend and LiveKit connectivity.');
    }
  }
  async toggle(){
    const r=this.room;if(!r||!this.connected())return;
    try{await r.localParticipant.setMicrophoneEnabled(this.muted());if(r===this.room)this.muted.set(!r.localParticipant.isMicrophoneEnabled);}
    catch{this.error.set('Microphone control failed.');this.end();}
  }
  end(){
    const r=this.room;this.room=undefined;this.agent=undefined;
    this.controller?.abort();window.clearInterval(this.timer);
    r?.removeAllListeners();void r?.disconnect(true);
    this.audio.forEach(a=>{a.pause();a.remove();});this.audio.clear();
    this.busy.set(false);this.connected.set(false);this.muted.set(false);this.activity.set(0);
    this.state.set('idle');this.connection.set('Disconnected');
  }
  ngOnDestroy(){this.end();}
}
