import { useState } from 'react';
import { apiRequest } from '../api.js';

const AuthForm = ({ onAuthenticated, onError }) => {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [isRegister, setIsRegister] = useState(false);
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (event) => {
    event.preventDefault();
    setLoading(true);
    onError('');

    try {
      const endpoint = isRegister ? '/auth/register' : '/auth/login';
      const result = await apiRequest(endpoint, {
        method: 'POST',
        token: '',
        body: { email, password },
      });
      onAuthenticated(result.access_token);
    } catch (err) {
      onError(err.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <form className="panel" onSubmit={handleSubmit}>
      <h1>{isRegister ? 'Register' : 'Sign in'}</h1>

      <label>
        Email
        <input
          type="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          required
        />
      </label>

      <label>
        Password
        <input
          type="password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          required
        />
      </label>

      <button className="button" type="submit" disabled={loading}>
        {loading ? 'Working…' : isRegister ? 'Register' : 'Sign in'}
      </button>

      <div className="toggle-row">
        <span>
          {isRegister ? 'Already have an account?' : 'New here?'}
        </span>
        <button
          type="button"
          className="toggle-link"
          onClick={() => setIsRegister((current) => !current)}
        >
          {isRegister ? 'Sign in' : 'Register'}
        </button>
      </div>
    </form>
  );
};

export default AuthForm;
