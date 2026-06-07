import { useState } from 'react';
import { apiRequest } from '../api.js';

const Sidebar = ({ conversations, selectedConversation, onSelect, onRefresh, token }) => {
  const [creating, setCreating] = useState(false);

  const handleNewConversation = async () => {
    setCreating(true);
    try {
      await apiRequest('/conversations/?title=New+Conversation', {
        method: 'POST',
        token,
      });
      await onRefresh();
    } catch (error) {
      console.error(error);
    } finally {
      setCreating(false);
    }
  };

  return (
    <div className="panel sidebar">
      <div className="toggle-row">
        <h2>Conversations</h2>
        <button className="button" type="button" onClick={handleNewConversation} disabled={creating}>
          +
        </button>
      </div>

      <div className="conversation-list">
        {conversations.length === 0 ? (
          <div>No conversations yet. Create one.</div>
        ) : (
          conversations.map((conversation) => (
            <button
              type="button"
              key={conversation.id}
              className={`conversation-item ${conversation.id === selectedConversation ? 'active' : ''}`}
              onClick={() => onSelect(conversation.id)}
            >
              {conversation.title}
            </button>
          ))
        )}
      </div>
    </div>
  );
};

export default Sidebar;
