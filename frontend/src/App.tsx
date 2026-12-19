import { useEffect, useState, type FormEvent } from 'react';

type Resource = {
  id: number;
  title: string;
  classification: string;
  allowed: boolean;
};

type Catalog = {
  user: { login: string; clearance: string };
  resources: Resource[];
};

type Feedback = { ok: boolean; message: string; status?: number };

class ApiError extends Error {
  constructor(readonly status: number, message: string) {
    super(message);
  }
}

async function api<T>(url: string, options?: RequestInit): Promise<{ data: T; status: number }> {
  const response = await fetch(url, options);
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    throw new ApiError(response.status, data?.detail ?? 'Сервер не смог обработать запрос.');
  }
  return { data, status: response.status };
}

function errorFeedback(error: unknown): Feedback {
  if (error instanceof ApiError) {
    return { ok: false, status: error.status, message: error.message };
  }
  return { ok: false, message: 'Не удалось связаться с сервером.' };
}

function Result({ feedback }: { feedback: Feedback | null }) {
  return (
    <div role="status">
      {feedback && (
        <p className={feedback.ok ? 'result result-ok' : 'result result-error'}>
          {feedback.status !== undefined && <strong>HTTP {feedback.status} · </strong>}
          {feedback.message}
        </p>
      )}
    </div>
  );
}

function ResourceCard({ resource }: { resource: Resource }) {
  const [feedback, setFeedback] = useState<Feedback | null>(null);
  const [opening, setOpening] = useState(false);

  async function openResource() {
    setOpening(true);
    try {
      const { data, status } = await api<{ content: string }>(`/api/resources/${resource.id}`);
      setFeedback({ ok: true, status, message: data.content });
    } catch (error) {
      setFeedback(errorFeedback(error));
    } finally {
      setOpening(false);
    }
  }

  return (
    <li className="resource">
      <div className="resource-row">
        <div>
          <h3>{resource.title}</h3>
          <div className="resource-meta">
            <code>{resource.classification}</code>
            <span className={resource.allowed ? 'allowed' : 'denied'}>
              {resource.allowed ? 'Доступен' : 'Доступ закрыт'}
            </span>
          </div>
        </div>
        <button
          className="secondary"
          type="button"
          onClick={openResource}
          disabled={opening}
          aria-label={`Открыть ресурс «${resource.title}»`}
        >
          {opening ? 'Проверяем…' : 'Открыть'}
        </button>
      </div>
      <Result feedback={feedback} />
    </li>
  );
}

export function App() {
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [catalogError, setCatalogError] = useState<Feedback | null>(null);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [registration, setRegistration] = useState<Feedback | null>(null);

  useEffect(() => {
    const request = new AbortController();
    api<Catalog>('/api/resources', { signal: request.signal })
      .then(({ data }) => setCatalog(data))
      .catch((error: unknown) => {
        if (!request.signal.aborted && !(error instanceof ApiError && error.status === 401)) {
          setCatalogError(errorFeedback(error));
        }
      })
      .finally(() => {
        if (!request.signal.aborted) setLoading(false);
      });
    return () => request.abort();
  }, []);

  async function register(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const formData = new FormData(form);
    const login = formData.get('login');
    const password = formData.get('password');
    setSubmitting(true);
    setRegistration(null);

    try {
      const { data, status } = await api<{ message: string }>('/api/register', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ login, password }),
      });
      setRegistration({ ok: true, status, message: data.message });
      form.reset();
      setCatalog(null);
      setCatalogError(null);

      try {
        const { data: nextCatalog } = await api<Catalog>('/api/resources');
        setCatalog(nextCatalog);
      } catch (error) {
        setCatalogError(errorFeedback(error));
      }
    } catch (error) {
      setRegistration(errorFeedback(error));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main>
      <h1>Регистрация и мандатный доступ</h1>
      <div className="layout">
        <section className="panel" aria-labelledby="registration-title">
          <h2 id="registration-title">Регистрация</h2>
          <form onSubmit={register}>
            <label htmlFor="login">Логин</label>
            <input id="login" name="login" autoComplete="username" aria-describedby="login-hint" required />
            <p className="hint" id="login-hint">3–32 символа. Латиница, цифры, <code>.</code> <code>_</code> <code>-</code></p>

            <label htmlFor="password">Пароль</label>
            <input id="password" name="password" type="password" autoComplete="new-password" aria-describedby="password-hint" required />
            <p className="hint" id="password-hint">От 8 символов. Заглавная и строчная буквы, цифра и спецсимвол.</p>

            <button type="submit" disabled={loading || submitting}>
              {submitting ? 'Создаём пользователя…' : 'Зарегистрироваться'}
            </button>
          </form>
          <Result feedback={registration} />
        </section>

        <section className="panel" aria-labelledby="resources-title">
          <h2 id="resources-title">Защищённые ресурсы</h2>
          {catalog ? (
            <>
              <p className="session">Пользователь <strong>{catalog.user.login}</strong> · допуск <code>{catalog.user.clearance}</code></p>
              <ul className="resource-list">
                {catalog.resources.map((resource) => (
                  <ResourceCard key={`${catalog.user.login}/${resource.id}`} resource={resource} />
                ))}
              </ul>
            </>
          ) : !catalogError && (
            <p className="session">{loading || submitting ? 'Загрузка…' : 'Зарегистрируйтесь, чтобы увидеть список ресурсов.'}</p>
          )}
          <Result feedback={catalogError} />
        </section>
      </div>
    </main>
  );
}
