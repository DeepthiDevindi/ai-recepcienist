import {Component, signal} from '@angular/core';
import {FormsModule} from '@angular/forms';
import {Studio} from './studio';

type Row = Record<string, unknown>;
type Page =
  | 'overview'
  | 'conversations'
  | 'vehicles'
  | 'knowledge'
  | 'unanswered'
  | 'escalations'
  | 'voice'
  | 'usage'
  | 'settings'
  | 'audit';
const API_BASE = window.location.port === '4200' ? 'http://127.0.0.1:8080' : '';

const NAV: {id: Page; label: string; icon: string}[] = [
  {id: 'overview', label: 'Overview', icon: '◫'},
  {id: 'conversations', label: 'Conversations', icon: '◷'},
  {id: 'vehicles', label: 'Vehicle Catalogue', icon: '▰'},
  {id: 'knowledge', label: 'Company Knowledge', icon: '▤'},
  {id: 'unanswered', label: 'Unanswered Questions', icon: '?'},
  {id: 'escalations', label: 'Human Escalations', icon: '↗'},
  {id: 'voice', label: 'Voice Testing', icon: '◉'},
  {id: 'usage', label: 'Usage and Costs', icon: '▥'},
  {id: 'settings', label: 'Settings', icon: '⚙'},
  {id: 'audit', label: 'Audit Logs', icon: '≡'},
];

@Component({
  selector: 'admin-app',
  standalone: true,
  imports: [FormsModule, Studio],
  templateUrl: './dashboard.html',
})
export class Dashboard {
  private generation = 0;
  readonly nav = NAV;
  readonly page = signal<Page>('overview');
  readonly loggedIn = signal(false);
  readonly role = signal('');
  readonly username = signal('');
  readonly password = signal('');
  readonly csrf = signal('');
  readonly loading = signal(false);
  readonly error = signal('');
  readonly result = signal<Row>({});
  readonly selected = signal<Row | null>(null);
  readonly search = signal('');
  readonly title = signal('');
  readonly category = signal('');
  readonly answer = signal('');
  readonly question = signal('');
  readonly unansweredId = signal<string | null>(null);
  readonly editingId = signal<string | null>(null);
  readonly languageFilter = signal('');
  readonly statusFilter = signal('');
  readonly vehicleYear = signal('');
  readonly vehicleStatus = signal('');
  readonly settingsText = signal('{\n  \n}');

  constructor() {
    void this.restore();
  }

  async request(path: string, init: RequestInit = {}): Promise<Row> {
    const headers = new Headers(init.headers);
    headers.set('Content-Type', 'application/json');
    if (init.method && init.method !== 'GET') headers.set('X-CSRF-Token', this.csrf());
    const response = await fetch(`${API_BASE}/api/v1/admin${path}`, {
      ...init,
      headers,
      credentials: 'include',
    });
    if (!response.ok) {
      if (response.status === 401) this.loggedIn.set(false);
      let message = 'Request could not be completed.';
      try {
        const body = await response.json() as {detail?: string};
        if (body.detail) message = body.detail;
      } catch {
        // Keep server internals out of the dashboard.
      }
      throw new Error(message);
    }
    return await response.json() as Row;
  }

  async restore() {
    try {
      const current = await this.request('/auth/me') as Row & {
        username: string; role: string; csrf_token: string;
      };
      this.csrf.set(current.csrf_token);
      this.username.set(current.username);
      this.role.set(current.role);
      this.loggedIn.set(true);
      await this.load();
    } catch {
      this.loggedIn.set(false);
    }
  }

  async signIn() {
    this.error.set('');
    this.loading.set(true);
    try {
      const data = await this.request('/auth/login', {
        method: 'POST',
        body: JSON.stringify({username: this.username(), password: this.password()}),
      }) as Row & {csrf_token: string; role: string};
      this.csrf.set(data.csrf_token);
      this.role.set(data.role);
      this.password.set('');
      this.loggedIn.set(true);
      await this.load();
    } catch (e) {
      this.error.set(e instanceof Error ? e.message : 'Sign-in failed.');
    } finally {
      this.loading.set(false);
    }
  }

  async signOut() {
    try {
      await this.request('/auth/logout', {method: 'POST'});
    } catch (e) {
      this.error.set(e instanceof Error ? e.message : 'Sign-out failed.');
    }
    this.loggedIn.set(false);
    this.generation++;
    this.csrf.set('');
    this.selected.set(null);
    this.result.set({});
    this.settingsText.set('{}');
    this.title.set('');this.answer.set('');this.question.set('');this.category.set('');
    this.editingId.set(null);this.unansweredId.set(null);
    this.search.set('');this.role.set('');
    this.page.set('overview');
  }

  async go(page: Page) {
    this.generation++;
    this.loading.set(false);
    this.result.set({});
    if (this.page()!==page) this.search.set('');
    this.page.set(page);
    this.selected.set(null);
    this.error.set('');
    if (page !== 'voice') await this.load();
  }

  async load() {
    if (!this.loggedIn() || this.page()==='voice') return;
    const version=++this.generation;
    this.loading.set(true);
    this.error.set('');
    try {
      const path: Record<Page, string> = {
        overview: '/dashboard',
        conversations: `/conversations?query=${encodeURIComponent(this.search())}&language=${this.languageFilter()}&status=${this.statusFilter()}`,
        vehicles: `/vehicles?query=${encodeURIComponent(this.search())}${this.vehicleYear()?"&year="+encodeURIComponent(this.vehicleYear()):""}&status=${this.vehicleStatus()}`,
        knowledge: '/knowledge',
        unanswered: '/unanswered',
        escalations: '/escalations',
        voice: '',
        usage: '/usage',
        settings: '/settings',
        audit: '/audit',
      };
      const result=await this.request(path[this.page()]);
      if(version!==this.generation)return;
      this.result.set(result);
      if (this.page() === 'settings') {
        const values = this.object(this.result()['settings']);
        this.settingsText.set(JSON.stringify(values, null, 2));
      }
    } catch (e) {
      if(version===this.generation)this.error.set(e instanceof Error ? e.message : 'Unable to load dashboard data.');
    } finally {
      if(version===this.generation)this.loading.set(false);
    }
  }

  async inspect(row: Row) {
    if (this.page() !== 'conversations') {
      this.selected.set(row);
      return;
    }
    try {
      const id = encodeURIComponent(String(row['id'] ?? ''));
      this.selected.set(await this.request(`/conversations/${id}`));
    } catch (e) {
      this.error.set(e instanceof Error ? e.message : 'Unable to inspect conversation.');
    }
  }

  async createKnowledge() {
    const unansweredId = this.unansweredId();
    const editingId = this.editingId();
    const path = unansweredId
      ? `/unanswered/${encodeURIComponent(unansweredId)}/knowledge`
      : editingId ? `/knowledge/${encodeURIComponent(editingId)}` : '/knowledge';
    try {
      await this.request(path, {
        method: editingId ? 'PUT' : 'POST',
        body: JSON.stringify({
          category: this.category(),
          title: this.title(),
          question: this.question() || null,
          answer: this.answer(),
        }),
      });
      this.title.set('');
      this.category.set('');
      this.question.set('');
      this.answer.set('');
      this.unansweredId.set(null);
      this.editingId.set(null);
      await this.load();
    } catch (e) {
      this.error.set(e instanceof Error ? e.message : 'Unable to save draft.');
    }
  }

  async approve(row: Row,active=true) {
    if (!confirm(active?'Approve and activate this administrator-authored knowledge entry?':'Remove this answer from receptionist retrieval?')) return;
    try {
      await this.request(`/knowledge/${encodeURIComponent(String(row['id']))}/approve?active=${active}&version=${row["version"]}`, {
        method: 'POST',
      });
      await this.load();
    } catch (e) {
      this.error.set(e instanceof Error ? e.message : 'Approval failed.');
    }
  }

  async editKnowledge(row: Row) {
    this.editingId.set(String(row['id']));
    this.unansweredId.set(null);
    this.category.set(String(row['category'] ?? ''));
    this.title.set(String(row['title'] ?? ''));
    this.question.set(String(row['question'] ?? ''));
    this.answer.set(String(row['answer'] ?? ''));
  }

  async draftUnanswered(row: Row) {
    this.unansweredId.set(String(row['id']));
    this.editingId.set(null);
    this.category.set(String(row['category'] ?? ''));
    this.title.set(String(row['question_redacted'] ?? 'Customer question').slice(0, 200));
    this.question.set(String(row['question_redacted'] ?? ''));
    this.answer.set('');
    await this.go('knowledge');
  }

  async showVersions(row: Row) {
    try {
      this.selected.set(await this.request(
        `/knowledge/${encodeURIComponent(String(row['id']))}/versions`,
      ));
    } catch (e) {
      this.error.set(e instanceof Error ? e.message : 'Unable to load knowledge history.');
    }
  }

  async resolve(row: Row) {
    const notes = prompt('Resolution notes (required):');
    if (!notes?.trim()) return;
    try {
      await this.request(`/escalations/${encodeURIComponent(String(row['id']))}`, {
        method: 'PATCH',
        body: JSON.stringify({status: 'resolved', resolution_notes: notes}),
      });
      await this.load();
    } catch (e) {
      this.error.set(e instanceof Error ? e.message : 'Escalation update failed.');
    }
  }

  async saveSettings() {
    try {
      const values = JSON.parse(this.settingsText()) as Row;
      await this.request('/settings', {method: 'PUT', body: JSON.stringify({values})});
      await this.load();
    } catch (e) {
      this.error.set(e instanceof Error ? e.message : 'Settings must be valid JSON.');
    }
  }

  items(key = 'items'): Row[] {
    const value = this.result()[key];
    return Array.isArray(value) ? value as Row[] : [];
  }

  itemsFrom(value: unknown): Row[] {
    return Array.isArray(value) ? value as Row[] : [];
  }

  pageTitle(): string {
    return this.nav.find(item => item.id === this.page())?.label ?? 'Overview';
  }

  object(value: unknown): Row {
    return value !== null && typeof value === 'object' && !Array.isArray(value)
      ? value as Row : {};
  }

  entries(value: unknown): {key: string; value: unknown}[] {
    return Object.entries(this.object(value)).map(([key, item]) => ({key, value: item}));
  }

  display(value: unknown): string {
    if (value === null || value === undefined || value === '') return '—';
    if (typeof value === 'object') return JSON.stringify(value);
    return String(value);
  }

  total(key: string): string {
    return this.display(this.object(this.result()['totals'])[key]);
  }
}
