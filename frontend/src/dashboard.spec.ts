import { TestBed } from '@angular/core/testing';
import { afterEach, expect, it, vi } from 'vitest';
import { Dashboard } from './dashboard';

afterEach(() => {vi.unstubAllGlobals(); TestBed.resetTestingModule();});

it('renders all ten authenticated pages without issuing voice tokens or an empty year', async () => {
  const requests:string[]=[];
  vi.stubGlobal('fetch',async (url:string)=>{
    requests.push(url);
    return Response.json(url.endsWith('/auth/me')?{username:'fixture',role:'admin',csrf_token:'fixture'}:{items:[],settings:{},totals:{}});
  });
  const fixture=TestBed.createComponent(Dashboard);
  await fixture.whenStable();
  fixture.detectChanges();
  const ui=fixture.componentInstance;
  expect(ui.loggedIn()).toBe(true);
  const buttons=fixture.nativeElement.querySelectorAll('nav button');
  expect(buttons.length).toBe(10);
  for(const [index,item] of ui.nav.entries()){
    buttons[index].click();
    await fixture.whenStable();
    fixture.detectChanges();
    expect(ui.page()).toBe(item.id);
    expect(buttons[index].classList.contains('active')).toBe(true);
    expect(fixture.nativeElement.querySelector('.content')?.textContent.trim()).toBeTruthy();
    expect(ui.error()).toBe('');
  }
  expect(requests.some(p=>p.includes('voice/session'))).toBe(false);
  expect(requests.find(p=>p.includes('/vehicles?'))).not.toContain('year=');
  await ui.signOut();fixture.detectChanges();
  expect(fixture.nativeElement.querySelector('nav')).toBeNull();
});
it('keeps the login screen on failed authentication',async()=>{
  vi.stubGlobal('fetch',async()=>Response.json({detail:'Denied'},{status:401}));
  const ui=new Dashboard();
  await ui.signIn();
  expect(ui.loggedIn()).toBe(false);
  expect(ui.error()).toBeTruthy();
});
