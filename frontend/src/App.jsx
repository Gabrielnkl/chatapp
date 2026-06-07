import { useEffect, useState } from 'react';
import { apiRequest } from './api.js';
import AuthForm from './components/AuthForm.jsx';
import ChatWindow from './components/ChatWindow.jsx';
import Sidebar from './components/Sidebar.jsx';

function App() {
  const [token, setToken] = useState(localStorage.getItem('token'));
  const [conversations, setConversations] = useState([]);
  const [selectedConversation, setSelectedConversation] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!token) {
      return;
    }

    async function loadConversations() {
      try {
        const data = await apiRequest('/conversations/', { token });
        setConversations(data);
        if (!selectedConversation && data.length > 0) {
          setSelectedConversation(data[0].id);
        }
      } catch (err) {
        setError(err.message);
      }
    }

    loadConversations();
  }, [token]);

  const handleAuth = (accessToken) => {
    localStorage.setItem('token', accessToken);
    setToken(accessToken);
    setError('');
  };

  const handleLogout = () => {
    localStorage.removeItem('token');
    setToken(null);
    setSelectedConversation(null);
    setConversations([]);
  };

  const refreshConversations = async () => {
    if (!token) return;
    try {
      const data = await apiRequest('/conversations/', { token });
      setConversations(data);
      if (!selectedConversation && data.length > 0) {
        setSelectedConversation(data[0].id);
      }
    } catch (err) {
      setError(err.message);
    }
  };

  if (!token) {
    return (
      <div className="app-shell">
        <div className="panel auth-panel">
          <h1>Multi-Agent Dispatcher</h1>
          <AuthForm onAuthenticated={handleAuth} onError={setError} />
          {error && <div className="error">{error}</div>}
        </div>
      </div>
    );
  }

  return (
    <div className="app-shell">
      <Sidebar
        conversations={conversations}
        selectedConversation={selectedConversation}
        onSelect={setSelectedConversation}
        onRefresh={refreshConversations}
        token={token}
      />
      <ChatWindow
        conversationId={selectedConversation}
        token={token}
        onError={setError}
        onRefreshConversations={refreshConversations}
      />
    </div>
  );
}

export default App;
