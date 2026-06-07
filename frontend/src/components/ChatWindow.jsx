import { useEffect, useState } from 'react';
import { apiRequest, connectStream } from '../api.js';
import AgentActivity from './AgentActivity.jsx';
import Message from './Message.jsx';

const ChatWindow = ({ conversationId, token, onError, onRefreshConversations }) => {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState('');
  const [activities, setActivities] = useState([]);
  const [isStreaming, setIsStreaming] = useState(false);
  const [currentRunId, setCurrentRunId] = useState(null);
  const [streamDraft, setStreamDraft] = useState('');

  useEffect(() => {
    if (!conversationId) {
      setMessages([]);
      return;
    }

    async function loadMessages() {
      try {
        const data = await apiRequest(`/conversations/${conversationId}/messages/`, { token });
        setMessages(data.map((message) => ({ ...message, content: String(message.content) })));
      } catch (error) {
        onError(error.message);
      }
    }

    loadMessages();
  }, [conversationId, token]);

  const handleSend = async () => {
    if (!input.trim() || !conversationId) {
      return;
    }

    setMessages((prev) => [...prev, { id: `user-${Date.now()}`, role: 'user', content: input }]);
    setInput('');
    setActivities([]);
    setStreamDraft('');
    setIsStreaming(true);

    try {
      const response = await apiRequest('/chat', {
        method: 'POST',
        token,
        body: { conversation_id: Number(conversationId), message: input },
      });
      setCurrentRunId(response.run_id);

      connectStream(response.run_id, token, {
        onAgentStarted: (event) => {
          setActivities((prev) => [
            ...prev,
            { agent: event.agent, status: 'running', idx: event.idx, detail: '' },
          ]);
        },
        onAgentDone: (event) => {
          setActivities((prev) =>
            prev.map((item) =>
              item.idx === event.idx && item.agent === event.agent
                ? { ...item, status: 'done', detail: event.summary ?? '' }
                : item
            )
          );
        },
        onAgentFailed: (event) => {
          setActivities((prev) =>
            prev.map((item) =>
              item.idx === event.idx && item.agent === event.agent
                ? { ...item, status: 'done', detail: `Failed: ${event.error}` }
                : item
            )
          );
        },
        onAssistantChunk: (event) => {
          setStreamDraft((prev) => prev + event.chunk);
        },
        onFinal: (event) => {
          setMessages((prev) => [...prev, { id: `assistant-${Date.now()}`, role: 'assistant', content: event.answer }]);
          setIsStreaming(false);
          setCurrentRunId(null);
          setStreamDraft('');
          onRefreshConversations();
        },
        onError: (event) => {
          setIsStreaming(false);
          setStreamDraft('');
          onError('Stream connection failed.');
        },
      });
    } catch (error) {
      setIsStreaming(false);
      onError(error.message);
    }
  };

  const canSend = !!conversationId && !isStreaming;

  return (
    <div className="chat-panel">
      <div className="chat-window">
        <div className="chat-header">
          <h2>Chat</h2>
          {conversationId ? null : <div>Select a conversation to begin.</div>}
        </div>

        <AgentActivity activities={activities} />

        <div className="messages">
          {messages.map((message) => (
            <Message key={message.id} role={message.role} content={message.content} />
          ))}
          {isStreaming && (
            <div className="message assistant">
              {streamDraft || 'Streaming assistant response...'}
            </div>
          )}
        </div>

        <div className="chat-input-row">
          <textarea
            className="chat-input"
            value={input}
            rows={3}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Send a message to the agent..."
            disabled={!conversationId || isStreaming}
          />
          <button className="button" type="button" onClick={handleSend} disabled={!canSend}>
            {isStreaming ? 'Running…' : 'Send'}
          </button>
        </div>
      </div>
    </div>
  );
};

export default ChatWindow;
