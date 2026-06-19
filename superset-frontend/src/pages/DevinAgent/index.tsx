import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useHistory, useParams } from 'react-router-dom';
import { styled } from '@apache-superset/core/theme';
import { t } from '@apache-superset/core/translation';
import { SupersetClient } from '@superset-ui/core';
import {
  Button,
  Card,
  Icons,
  Input,
  Tag,
  Typography,
} from '@superset-ui/core/components';
import { makeUrl } from 'src/utils/pathUtils';

type ChatSummary = { id: string; title: string; changed_on: string | null };

type StageKey = 'find' | 'transform' | 'visualize';
type StageState = 'pending' | 'active' | 'done';

const STAGES: { key: StageKey; label: string }[] = [
  { key: 'find', label: t('Find data') },
  { key: 'transform', label: t('Transform data') },
  { key: 'visualize', label: t('Visualize') },
];

type AgentEvent = {
  type: string;
  text?: string;
  stage?: StageKey;
  title?: string;
  status?: string;
  tool_call_id?: string;
  url?: string;
  kind?: string;
  message?: string;
  model?: string;
  dashboard_url?: string | null;
  links?: string[];
  attempt?: number;
  reconnecting?: boolean;
};

type AgentLink = { url: string; kind: string };
type ToolEntry = { id: string; title: string; status: string };

type FollowContext = {
  parent_request: string;
  artifact_url: string;
  artifact_kind: 'chart' | 'dashboard';
  artifact_label: string;
};

type RetryableError = Error & { retryable?: boolean };

type Turn = {
  prompt: string;
  parentLabel?: string;
  model?: string;
  reasoning: string;
  message: string;
  tools: ToolEntry[];
  stages: Record<StageKey, StageState>;
  links: AgentLink[];
  dashboardUrl?: string | null;
  status: 'running' | 'done' | 'error';
  error?: string;
};

const Shell = styled.div`
  display: flex;
  height: 100%;
  width: 100%;
  min-height: 0;
`;

const Sidebar = styled.div`
  ${({ theme }) => `
    width: 240px;
    flex-shrink: 0;
    border-inline-end: 1px solid ${theme.colorBorderSecondary};
    display: flex;
    flex-direction: column;
    padding: ${theme.sizeUnit * 3}px ${theme.sizeUnit * 2}px;
    gap: ${theme.sizeUnit * 2}px;
    overflow-y: auto;
  `}
`;

const ChatLink = styled(Link)`
  ${({ theme }) => `
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: ${theme.sizeUnit}px;
    padding: ${theme.sizeUnit}px ${theme.sizeUnit * 2}px;
    border-radius: ${theme.borderRadius}px;
    color: ${theme.colorText};
    text-decoration: none;
    &:hover { background: ${theme.colorBgTextHover}; }
    &.active { background: ${theme.colorPrimaryBg}; }
    .anticon { opacity: 0; }
    &:hover .anticon { opacity: 0.6; }
  `}
`;

const Page = styled.div`
  ${({ theme }) => `
    display: flex;
    flex-direction: column;
    height: 100%;
    padding: ${theme.sizeUnit * 4}px;
    gap: ${theme.sizeUnit * 3}px;
    max-width: 1000px;
    margin: 0 auto;
    width: 100%;
    min-width: 0;
  `}
`;

const Header = styled.div`
  ${({ theme }) => `
    display: flex;
    align-items: center;
    gap: ${theme.sizeUnit * 2}px;
  `}
`;

const Transcript = styled.div`
  ${({ theme }) => `
    flex: 1;
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: ${theme.sizeUnit * 4}px;
    padding-right: ${theme.sizeUnit}px;
  `}
`;

const Stages = styled.div`
  ${({ theme }) => `
    display: flex;
    flex-wrap: wrap;
    gap: ${theme.sizeUnit * 2}px;
    margin: ${theme.sizeUnit * 2}px 0;
  `}
`;

const Toggle = styled.button`
  ${({ theme }) => `
    background: none;
    border: none;
    cursor: pointer;
    color: ${theme.colorTextSecondary};
    font-weight: ${theme.fontWeightStrong};
    padding: ${theme.sizeUnit}px 0;
    display: flex;
    align-items: center;
    gap: ${theme.sizeUnit}px;
  `}
`;

const Mono = styled.pre`
  ${({ theme }) => `
    background: ${theme.colorBgLayout};
    border-radius: ${theme.borderRadius}px;
    padding: ${theme.sizeUnit * 2}px;
    font-size: ${theme.fontSizeSM}px;
    line-height: 1.5;
    max-height: 240px;
    overflow-y: auto;
    margin: ${theme.sizeUnit}px 0 ${theme.sizeUnit * 2}px;
    white-space: pre-wrap;
    word-break: break-word;
  `}
`;

const Artifact = styled.div`
  ${({ theme }) => `
    border: 1px solid ${theme.colorBorderSecondary};
    border-radius: ${theme.borderRadius}px;
    padding: ${theme.sizeUnit * 3}px;
    margin-top: ${theme.sizeUnit * 2}px;
  `}
`;

const FollowRow = styled.div`
  ${({ theme }) => `
    display: flex;
    gap: ${theme.sizeUnit * 2}px;
    margin-top: ${theme.sizeUnit * 2}px;
  `}
`;

const DashboardFrame = styled.iframe`
  ${({ theme }) => `
    width: 100%;
    height: 480px;
    border: 1px solid ${theme.colorBorder};
    border-radius: ${theme.borderRadius}px;
    margin-top: ${theme.sizeUnit * 2}px;
  `}
`;

const Composer = styled.div`
  ${({ theme }) => `
    display: flex;
    gap: ${theme.sizeUnit * 2}px;
    align-items: flex-end;
  `}
`;

const newStages = (): Record<StageKey, StageState> => ({
  find: 'pending',
  transform: 'pending',
  visualize: 'pending',
});

/** Collapsible, auto-scrolling text panel used for reasoning and activity. */
function Panel({
  title,
  body,
  live,
  defaultOpen,
}: {
  title: string;
  body: string;
  live?: boolean;
  defaultOpen?: boolean;
}) {
  const [open, setOpen] = useState(!!defaultOpen);
  const ref = useRef<HTMLPreElement>(null);
  useEffect(() => {
    if (open && live) ref.current?.scrollTo({ top: 1e9 });
  }, [body, open, live]);
  if (!body) return null;
  return (
    <div>
      <Toggle type="button" onClick={() => setOpen(o => !o)}>
        {open ? '▾' : '▸'} {title}
        {live && (
          <Tag color="processing" style={{ marginInlineStart: 4 }}>
            {t('live')}
          </Tag>
        )}
      </Toggle>
      {open && <Mono ref={ref}>{body}</Mono>}
    </div>
  );
}

/** Compact single-line composer that appears under each created graph. */
function FollowUpBar({
  onSubmit,
  busy,
}: {
  onSubmit: (text: string) => void;
  busy: boolean;
}) {
  const [value, setValue] = useState('');
  const submit = () => {
    const text = value.trim();
    if (text) {
      onSubmit(text);
      setValue('');
    }
  };
  return (
    <FollowRow>
      <Input
        value={value}
        onChange={e => setValue(e.target.value)}
        onPressEnter={submit}
        placeholder={t(
          'Follow up — create a variant (e.g. make it a bar chart, split by year)',
        )}
        disabled={busy}
        prefix={<Icons.ThunderboltOutlined />}
      />
      <Button onClick={submit} disabled={busy || !value.trim()}>
        {t('Variant')}
      </Button>
    </FollowRow>
  );
}

export default function DevinAgent() {
  const { chatId: routeChatId } = useParams<{ chatId?: string }>();
  const history = useHistory();
  const [input, setInput] = useState('');
  const [turns, setTurns] = useState<Turn[]>([]);
  const [busy, setBusy] = useState(false);
  const [chats, setChats] = useState<ChatSummary[]>([]);
  const transcriptRef = useRef<HTMLDivElement>(null);
  // The persisted chat id we own. Tracks routeChatId, but is set eagerly when we
  // create a chat so the load effect doesn't re-fetch over a streaming session.
  const chatIdRef = useRef<string | undefined>(routeChatId);

  useEffect(() => {
    transcriptRef.current?.scrollTo({ top: 1e9, behavior: 'smooth' });
  }, [turns]);

  const refreshList = useCallback(() => {
    SupersetClient.get({ endpoint: makeUrl('/devin/api/chats') })
      .then(({ json }) => setChats((json as { result: ChatSummary[] }).result))
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    refreshList();
  }, [refreshList]);

  // Load a saved chat when the URL points at one we haven't already loaded.
  useEffect(() => {
    if (!routeChatId) {
      chatIdRef.current = undefined;
      setTurns([]);
      return;
    }
    if (routeChatId === chatIdRef.current && turns.length) return;
    chatIdRef.current = routeChatId;
    SupersetClient.get({
      endpoint: makeUrl(`/devin/api/chats/${routeChatId}`),
    })
      .then(({ json }) => setTurns((json as { turns: Turn[] }).turns ?? []))
      .catch(() => history.replace('/devin/'));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [routeChatId]);

  // Persist the transcript: create on first save, replace thereafter.
  const persist = useCallback(
    (snapshot: Turn[]) => {
      if (!snapshot.length) return;
      const id = chatIdRef.current;
      if (id) {
        SupersetClient.put({
          endpoint: makeUrl(`/devin/api/chats/${id}`),
          jsonPayload: { turns: snapshot },
        })
          .then(() => refreshList())
          .catch(() => undefined);
      } else {
        SupersetClient.post({
          endpoint: makeUrl('/devin/api/chats'),
          jsonPayload: { turns: snapshot },
        })
          .then(({ json }) => {
            const newId = (json as { id: string }).id;
            chatIdRef.current = newId;
            history.replace(`/devin/${newId}`);
            refreshList();
          })
          .catch(() => undefined);
      }
    },
    [history, refreshList],
  );

  const deleteChat = useCallback(
    (id: string, e: React.MouseEvent) => {
      e.preventDefault();
      e.stopPropagation();
      SupersetClient.delete({
        endpoint: makeUrl(`/devin/api/chats/${id}`),
      })
        .then(() => {
          refreshList();
          if (id === chatIdRef.current) history.push('/devin/');
        })
        .catch(() => undefined);
    },
    [history, refreshList],
  );

  const patchLast = useCallback((fn: (turn: Turn) => Turn) => {
    setTurns(prev => {
      if (!prev.length) return prev;
      const next = prev.slice();
      next[next.length - 1] = fn(next[next.length - 1]);
      return next;
    });
  }, []);

  const apply = useCallback(
    (event: AgentEvent) => {
      switch (event.type) {
        case 'session_start':
          patchLast(turn => ({ ...turn, model: event.model }));
          break;
        case 'stage_start':
          if (event.stage)
            patchLast(turn => ({
              ...turn,
              stages: { ...turn.stages, [event.stage as StageKey]: 'active' },
            }));
          break;
        case 'stage_complete':
          if (event.stage)
            patchLast(turn => ({
              ...turn,
              stages: { ...turn.stages, [event.stage as StageKey]: 'done' },
            }));
          break;
        case 'thought':
          patchLast(turn => ({
            ...turn,
            reasoning: turn.reasoning + (event.text ?? ''),
          }));
          break;
        case 'message':
          patchLast(turn => ({
            ...turn,
            message: turn.message + (event.text ?? ''),
          }));
          break;
        case 'tool_call':
          patchLast(turn => ({
            ...turn,
            tools: [
              ...turn.tools,
              {
                id: event.tool_call_id ?? `${turn.tools.length}`,
                title: event.title ?? t('tool'),
                status: event.status ?? 'in_progress',
              },
            ],
          }));
          break;
        case 'tool_update':
          patchLast(turn => ({
            ...turn,
            tools: turn.tools.map(tool =>
              tool.id === event.tool_call_id
                ? { ...tool, status: event.status ?? tool.status }
                : tool,
            ),
          }));
          break;
        case 'link':
          if (event.url)
            patchLast(turn => ({
              ...turn,
              links: turn.links.some(l => l.url === event.url)
                ? turn.links
                : [
                    ...turn.links,
                    { url: event.url as string, kind: event.kind ?? 'chart' },
                  ],
            }));
          break;
        case 'model_fallback':
          patchLast(turn => ({ ...turn, model: event.model }));
          break;
        case 'retry':
          patchLast(turn => ({
            ...turn,
            reasoning: `${turn.reasoning}\n↻ ${
              event.reconnecting ? t('reconnecting to agent') : t('retrying')
            } (${event.attempt})…\n`,
          }));
          break;
        case 'complete':
          patchLast(turn => ({
            ...turn,
            status: 'done',
            dashboardUrl: event.dashboard_url ?? turn.dashboardUrl,
          }));
          break;
        case 'error':
          patchLast(turn => ({
            ...turn,
            status: 'error',
            error: event.message,
          }));
          break;
        default:
          break;
      }
    },
    [patchLast],
  );

  const send = useCallback(
    async (prompt: string, context?: FollowContext) => {
      if (!prompt || busy) return;
      setBusy(true);
      setTurns(prev => [
        ...prev,
        {
          prompt,
          parentLabel: context?.artifact_label,
          reasoning: '',
          message: '',
          tools: [],
          stages: newStages(),
          links: [],
          status: 'running',
        },
      ]);

      // Stream one attempt. Returns true if the request reached the server
      // (so the pipeline is running and a transport drop must NOT re-POST, to
      // avoid launching a duplicate agent); false if the connection failed
      // before any byte arrived, which is safe to retry.
      const stream = async (): Promise<boolean> => {
        const csrfToken = await SupersetClient.getCSRFToken();
        const headers: Record<string, string> = {
          'Content-Type': 'application/json',
        };
        if (csrfToken) {
          headers['X-CSRFToken'] = csrfToken;
        }
        const response = await fetch(makeUrl('/devin/api/chat'), {
          method: 'POST',
          credentials: 'same-origin',
          headers,
          body: JSON.stringify({ message: prompt, context }),
        });
        if (!response.ok) {
          const text = await response.text();
          let message = text || response.statusText;
          try {
            const payload = JSON.parse(text) as { error?: string };
            message = payload.error ?? message;
          } catch {
            // Use the plain text response body.
          }
          const retryable = [502, 503, 504, 429].includes(response.status);
          const err = new Error(message);
          (err as RetryableError).retryable = retryable;
          throw err;
        }
        if (!response.body) throw new Error(t('No response stream'));

        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';
        for (;;) {
          const { done, value } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const frames = buffer.split('\n\n');
          buffer = frames.pop() ?? '';
          frames.forEach(frame => {
            const line = frame.split('\n').find(l => l.startsWith('data: '));
            if (!line) return;
            const payload = line.slice(6).trim();
            if (!payload) return;
            try {
              apply(JSON.parse(payload) as AgentEvent);
            } catch {
              // ignore keep-alive / malformed frames
            }
          });
        }
        return true;
      };

      const MAX_RECONNECTS = 3;
      try {
        for (let attempt = 0; ; attempt += 1) {
          try {
            await stream();
            break;
          } catch (err) {
            // Retry on transport failures (connection refused, DNS, etc.)
            // and retryable server errors (502, 503, 504, 429). Once the
            // server is streaming, the backend handles agent retries itself.
            const transport =
              err instanceof TypeError ||
              (err instanceof Error &&
                /network|fetch|load failed/i.test(err.message));
            const serverRetryable =
              err instanceof Error && (err as RetryableError).retryable === true;
            if ((transport || serverRetryable) && attempt < MAX_RECONNECTS) {
              const wait = Math.min(2 ** attempt, 8);
              patchLast(turn => ({
                ...turn,
                status: 'running',
                error: t('Connection lost — reconnecting (%s)…', attempt + 1),
              }));
              // eslint-disable-next-line no-await-in-loop
              await new Promise(r => {
                setTimeout(r, wait * 1000);
              });
              continue;
            }
            throw err;
          }
        }
        patchLast(turn =>
          turn.status === 'running' ? { ...turn, error: undefined } : turn,
        );
      } catch (err) {
        patchLast(turn => ({
          ...turn,
          status: 'error',
          error: err instanceof Error ? err.message : String(err),
        }));
      } finally {
        setBusy(false);
        // Read the committed turns synchronously and persist the transcript.
        setTurns(prev => {
          persist(prev);
          return prev;
        });
      }
    },
    [apply, busy, patchLast, persist],
  );

  const sendRoot = useCallback(() => {
    const prompt = input.trim();
    if (!prompt) return;
    setInput('');
    send(prompt);
  }, [input, send]);

  return (
    <Shell>
      <Sidebar>
        <Button
          type="primary"
          icon={<Icons.PlusOutlined />}
          onClick={() => history.push('/devin/')}
          block
        >
          {t('New chat')}
        </Button>
        {chats.map(chat => (
          <ChatLink
            key={chat.id}
            to={`/devin/${chat.id}`}
            className={chat.id === routeChatId ? 'active' : ''}
          >
            <Typography.Text ellipsis style={{ flex: 1 }}>
              {chat.title || t('Untitled')}
            </Typography.Text>
            <Icons.DeleteOutlined onClick={e => deleteChat(chat.id, e)} />
          </ChatLink>
        ))}
      </Sidebar>
      <Page>
        <Header>
          <Icons.ThunderboltOutlined style={{ fontSize: 28 }} />
          <div>
            <Typography.Title level={3} style={{ margin: 0 }}>
              {t('Devin AI')}
            </Typography.Title>
            <Typography.Text type="secondary">
              {t(
                'Describe what you want to see — Devin finds data, models it, and builds a dashboard. Then refine any chart into a variant.',
              )}
            </Typography.Text>
          </div>
        </Header>

        <Transcript ref={transcriptRef}>
          {turns.map((turn, idx) => (
            <Card key={idx} size="small">
              {turn.parentLabel && (
                <Typography.Text type="secondary">
                  {t('↳ variant of %s', turn.parentLabel)}
                </Typography.Text>
              )}
              <Typography.Title
                level={5}
                style={{ marginTop: turn.parentLabel ? 4 : 0 }}
              >
                {turn.prompt}
              </Typography.Title>

              <Stages>
                {STAGES.map(stage => (
                  <Tag
                    key={stage.key}
                    color={
                      turn.stages[stage.key] === 'done'
                        ? 'success'
                        : turn.stages[stage.key] === 'active'
                          ? 'processing'
                          : 'default'
                    }
                  >
                    {stage.label}
                  </Tag>
                ))}
                {turn.model && <Tag>{turn.model}</Tag>}
              </Stages>

              <Panel
                title={t('Reasoning')}
                body={turn.reasoning}
                live={turn.status === 'running'}
                defaultOpen={turn.status === 'running'}
              />
              <Panel
                title={t('Activity (%s steps)', turn.tools.length)}
                body={turn.tools
                  .map(
                    tool =>
                      `${tool.status === 'completed' ? '✓' : '⋯'} ${tool.title}`,
                  )
                  .join('\n')}
              />

              {turn.message && (
                <Typography.Paragraph style={{ whiteSpace: 'pre-wrap' }}>
                  {turn.message}
                </Typography.Paragraph>
              )}

              {turn.links
                .filter(l => l.kind !== 'dashboard')
                .map(link => (
                  <Artifact key={link.url}>
                    <Typography.Link href={link.url} target="_blank">
                      {t('Open chart')} ↗
                    </Typography.Link>
                    <FollowUpBar
                      busy={busy}
                      onSubmit={text =>
                        send(text, {
                          parent_request: turn.prompt,
                          artifact_url: link.url,
                          artifact_kind: 'chart',
                          artifact_label: t('a chart'),
                        })
                      }
                    />
                  </Artifact>
                ))}

              {turn.dashboardUrl && (
                <Artifact>
                  <Typography.Title level={5} style={{ margin: 0 }}>
                    <Typography.Link href={turn.dashboardUrl} target="_blank">
                      {t('Open dashboard')} ↗
                    </Typography.Link>
                  </Typography.Title>
                  <DashboardFrame
                    title={t('Dashboard preview')}
                    src={`${turn.dashboardUrl}?standalone=1`}
                  />
                  <FollowUpBar
                    busy={busy}
                    onSubmit={text =>
                      send(text, {
                        parent_request: turn.prompt,
                        artifact_url: turn.dashboardUrl as string,
                        artifact_kind: 'dashboard',
                        artifact_label: t('this dashboard'),
                      })
                    }
                  />
                </Artifact>
              )}

              {turn.status === 'error' && (
                <Typography.Text type="danger">{turn.error}</Typography.Text>
              )}
              {turn.status === 'running' &&
                !turn.message &&
                !turn.reasoning && (
                  <Typography.Text type="secondary">
                    {t('Thinking…')}
                  </Typography.Text>
                )}
            </Card>
          ))}
        </Transcript>

        <Composer>
          <Input.TextArea
            value={input}
            onChange={e => setInput(e.target.value)}
            onPressEnter={e => {
              if (!e.shiftKey) {
                e.preventDefault();
                sendRoot();
              }
            }}
            placeholder={t(
              'e.g. Show births per year as a line chart from the example data',
            )}
            autoSize={{ minRows: 1, maxRows: 4 }}
            disabled={busy}
          />
          <Button
            type="primary"
            onClick={sendRoot}
            loading={busy}
            disabled={!input.trim()}
          >
            {t('Send')}
          </Button>
        </Composer>
      </Page>
    </Shell>
  );
}
