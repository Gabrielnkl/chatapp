const Message = ({ role, content }) => {
  return (
    <div className={`message ${role}`}>
      <div className="message role">{role}</div>
      <div>{content}</div>
    </div>
  );
};

export default Message;
