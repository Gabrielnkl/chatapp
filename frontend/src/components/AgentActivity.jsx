const AgentActivity = ({ activities }) => {
  return (
    <div className="agent-activity">
      <h2>Agent activity</h2>
      {activities.length === 0 ? (
        <div>No agents running yet.</div>
      ) : (
        activities.map((activity) => (
          <div className="activity-row" key={`${activity.agent}-${activity.idx}`}>
            <div className={`activity-dot ${activity.status}`} />
            <div>
              <strong>
                {activity.status === 'running' ? '⟳' : '✓'} {activity.agent}
              </strong>
              {activity.status === 'done' && activity.detail ? (
                <div>{activity.detail}</div>
              ) : null}
            </div>
          </div>
        ))
      )}
    </div>
  );
};

export default AgentActivity;
