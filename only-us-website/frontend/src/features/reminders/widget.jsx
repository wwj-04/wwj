import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { createRoot } from 'react-dom/client';

const API = '';
const STATUS_LABELS = {
  pending: '待提醒',
  sent: '已发送',
  cancelled: '已取消',
  failed: '待重试',
};

function readJson(key) {
  try {
    return JSON.parse(localStorage.getItem(key) || 'null');
  } catch {
    return null;
  }
}

function toInputDate(value = new Date(Date.now() + 10 * 60 * 1000)) {
  const date = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(date.getTime())) return '';
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60_000);
  return local.toISOString().slice(0, 16);
}

function formatTime(value) {
  if (!value) return '';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function relativeTarget(value) {
  const time = new Date(value).getTime();
  if (Number.isNaN(time)) return '';
  const diff = time - Date.now();
  const abs = Math.abs(diff);
  const minute = 60_000;
  const hour = 60 * minute;
  const day = 24 * hour;
  const text = abs < hour
    ? `${Math.max(1, Math.round(abs / minute))}分钟`
    : abs < day
      ? `${Math.round(abs / hour)}小时`
      : `${Math.round(abs / day)}天`;
  return diff >= 0 ? `${text}后` : `${text}前`;
}

function ReminderWidget() {
  const [session, setSession] = useState(() => ({ user: readJson('loveUser'), space: readJson('loveSpace') }));
  const [items, setItems] = useState([]);
  const [tab, setTab] = useState('pending');
  const [content, setContent] = useState('');
  const [remindAt, setRemindAt] = useState(() => toInputDate());
  const [editing, setEditing] = useState(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [collapsed, setCollapsed] = useState(true);

  const user = session.user;
  const space = session.space;
  const ready = Boolean(user?.token && space?.id);

  const headers = useMemo(() => ({
    'Content-Type': 'application/json',
    Authorization: `Bearer ${user?.token || ''}`,
    'X-Space-Id': String(space?.id || ''),
  }), [user?.token, space?.id]);

  const notify = useCallback((text) => {
    setMessage(text);
    window.clearTimeout(notify.timer);
    notify.timer = window.setTimeout(() => setMessage(''), 3200);
  }, []);

  const api = useCallback(async (path, options = {}) => {
    const response = await fetch(`${API}${path}`, {
      cache: 'no-store',
      ...options,
      headers: { ...headers, ...(options.headers || {}) },
    });
    const text = await response.text();
    const data = text ? JSON.parse(text) : {};
    if (!response.ok) throw new Error(data.detail || '提醒操作失败');
    return data;
  }, [headers]);

  const refresh = useCallback(async () => {
    if (!ready) return;
    const data = await api('/api/reminders');
    setItems(data.items || []);
  }, [api, ready]);

  useEffect(() => {
    const sync = () => {
      const next = { user: readJson('loveUser'), space: readJson('loveSpace') };
      setSession((current) => {
        if (current.user?.token === next.user?.token && current.space?.id === next.space?.id) return current;
        return next;
      });
    };
    sync();
    const id = window.setInterval(sync, 1200);
    window.addEventListener('storage', sync);
    window.addEventListener('love-app-refresh', sync);
    return () => {
      window.clearInterval(id);
      window.removeEventListener('storage', sync);
      window.removeEventListener('love-app-refresh', sync);
    };
  }, []);

  useEffect(() => { refresh().catch(() => {}); }, [refresh]);

  useEffect(() => {
    if (!ready) return undefined;
    const id = window.setInterval(() => {
      refresh().catch(() => {});
    }, 45_000);
    return () => window.clearInterval(id);
  }, [ready, refresh]);

  useEffect(() => {
    const onWs = (event) => {
      const data = event.detail || {};
      if (data.space_id && Number(data.space_id) !== Number(space?.id)) return;
      if (data.type === 'reminder') {
        notify(`提醒到了：${data.payload?.content || ''}`);
        setTab('sent');
        refresh().catch(() => {});
      }
      if (data.type === 'reminder_update') {
        refresh().catch(() => {});
      }
    };
    window.addEventListener('love-ws', onWs);
    return () => window.removeEventListener('love-ws', onWs);
  }, [notify, refresh, space?.id]);

  async function submit(event) {
    event.preventDefault();
    if (!content.trim()) return notify('先写一句要提醒TA的话');
    const date = new Date(remindAt);
    if (Number.isNaN(date.getTime()) || date <= new Date()) return notify('提醒时间要选在之后');
    setBusy(true);
    try {
      const body = JSON.stringify({ content: content.trim(), remind_at: date.toISOString() });
      if (editing) {
        await api(`/api/reminders/${editing.id}`, { method: 'PATCH', body });
        notify('提醒已更新');
      } else {
        await api('/api/reminders', { method: 'POST', body });
        notify('提醒已保存，到点会提醒TA');
      }
      setContent('');
      setEditing(null);
      setRemindAt(toInputDate());
      setTab('pending');
      await refresh();
    } catch (error) {
      notify(error.message || '保存失败');
    } finally {
      setBusy(false);
    }
  }

  async function cancel(item) {
    setBusy(true);
    try {
      await api(`/api/reminders/${item.id}/cancel`, { method: 'POST' });
      notify('提醒已取消');
      await refresh();
    } catch (error) {
      notify(error.message || '取消失败');
    } finally {
      setBusy(false);
    }
  }

  function startEdit(item) {
    setEditing(item);
    setContent(item.content || '');
    setRemindAt(toInputDate(item.remind_at));
  }

  if (!ready) return null;

  const filtered = items.filter((item) => item.status === tab);
  const pendingCount = items.filter((item) => item.status === 'pending').length;
  const receiverName = items.find((item) => item.mine)?.receiver_name || 'TA';

  return (
    <aside className={`reminder-widget ${collapsed ? 'is-collapsed' : ''}`}>
      <button className="reminder-toggle" onClick={() => setCollapsed((value) => !value)} type="button">
        {collapsed ? `提醒TA ${pendingCount ? pendingCount : ''}` : '收起'}
      </button>
      {!collapsed && (
        <>
          <header>
            <span>Only us</span>
            <h2>提醒TA</h2>
            <p>到时间后提醒 {receiverName}</p>
          </header>
          <form onSubmit={submit}>
            <textarea
              maxLength={200}
              onChange={(event) => setContent(event.target.value)}
              placeholder="比如：记得喝水、早点休息、别忘了吃饭"
              value={content}
            />
            <div className="reminder-form-row">
              <input min={toInputDate()} onChange={(event) => setRemindAt(event.target.value)} type="datetime-local" value={remindAt} />
              <button disabled={busy} type="submit">{editing ? '保存' : '创建'}</button>
            </div>
            <small>{content.length}/200 {editing && <button onClick={() => { setEditing(null); setContent(''); setRemindAt(toInputDate()); }} type="button">取消编辑</button>}</small>
          </form>
          <nav>
            {['pending', 'sent', 'cancelled'].map((key) => (
              <button className={tab === key ? 'active' : ''} key={key} onClick={() => setTab(key)} type="button">
                {STATUS_LABELS[key]}
              </button>
            ))}
          </nav>
          <div className="reminder-list">
            {filtered.slice(0, 6).map((item) => (
              <article key={item.id}>
                <div>
                  <b>{item.content}</b>
                  <span>{formatTime(item.remind_at)} · {relativeTarget(item.remind_at)}</span>
                  {item.failure_reason && <em>{item.failure_reason}</em>}
                </div>
                {item.status === 'pending' && item.mine && (
                  <div className="reminder-actions">
                    <button disabled={busy} onClick={() => startEdit(item)} type="button">改</button>
                    <button disabled={busy} onClick={() => cancel(item)} type="button">取消</button>
                  </div>
                )}
              </article>
            ))}
            {!filtered.length && <p className="reminder-empty">这里还没有{STATUS_LABELS[tab]}</p>}
          </div>
        </>
      )}
      {message && <div className="reminder-toast">{message}</div>}
    </aside>
  );
}

const root = document.createElement('div');
root.id = 'reminders-widget-root';
document.body.appendChild(root);
createRoot(root).render(<ReminderWidget />);
