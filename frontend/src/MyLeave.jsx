// Only displays data, so it has no state of its own.
export default function MyLeave({ balance, requests, error }) {
  return (
    <section className="panel leave" aria-label="My leave">
      {error && <p className="error" role="alert">{error}</p>}

      {balance && (
        <>
          <h2>Days left in {balance.year}</h2>
          <dl>
            {['vacation', 'sick', 'personal'].map((type) => (
              <div key={type}>
                <dt>{type}</dt>
                <dd>
                  {balance[type].remaining} <small>of {balance[type].entitled}</small>
                </dd>
              </div>
            ))}
          </dl>
        </>
      )}

      <h2>My requests</h2>
      <table>
        <thead>
          <tr>
            <th>Type</th>
            <th>Dates</th>
            <th>Days</th>
            <th>Status</th>
          </tr>
        </thead>
        <tbody>
          {requests.map((request) => (
            <tr key={request.id}>
              <td>{request.leave_type}</td>
              <td>
                {request.start_date}
                {request.end_date !== request.start_date && <> to {request.end_date}</>}
              </td>
              <td>{request.days}</td>
              <td className={`status-${request.status}`}>{request.status}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  )
}
