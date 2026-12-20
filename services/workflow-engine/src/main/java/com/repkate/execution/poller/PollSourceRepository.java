package com.repkate.execution.poller;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.Duration;
import java.time.Instant;
import java.util.List;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;
import org.springframework.transaction.annotation.Transactional;

/**
 * The poller's only database access, and the only table this service touches.
 *
 * <p>Plain SQL rather than an ORM on purpose: {@code poll_source} is a contract
 * owned by the backend's migrations, so mapping it with entity annotations here
 * would create a second, silently diverging definition of the same table.
 */
@Repository
public class PollSourceRepository {

    /**
     * {@code SKIP LOCKED} is the entire coordination story: several poller
     * containers can run this at once and each takes different rows, with no
     * leader election, no distributed lock, and nothing to debug at 3am.
     */
    private static final String CLAIM_DUE = """
            SELECT id, account_id, workflow_id, workflow_version_id, capability_ref,
                   connection_id, cursor, interval_sec, consecutive_empty,
                   dedupe_key_path, case_key_path
              FROM poll_source
             WHERE status = 'active'
               AND next_poll_at <= now()
             ORDER BY next_poll_at
             LIMIT :limit
               FOR UPDATE SKIP LOCKED
            """;

    private static final String ADVANCE = """
            UPDATE poll_source
               SET cursor = :cursor,
                   consecutive_empty = :consecutiveEmpty,
                   next_poll_at = :nextPollAt,
                   updated_at = now()
             WHERE id = :id
            """;

    /** Leaves the cursor alone — only defers the next attempt. */
    private static final String DEFER = """
            UPDATE poll_source
               SET next_poll_at = :nextPollAt,
                   updated_at = now()
             WHERE id = :id
            """;

    private final JdbcClient jdbc;

    public PollSourceRepository(JdbcClient jdbc) {
        this.jdbc = jdbc;
    }

    /**
     * Claim due sources. Must run inside the caller's transaction — the row locks
     * only hold for as long as it does, which is what stops two pollers from
     * fetching the same source.
     */
    @Transactional
    public List<PollSource> claimDue(int limit) {
        return jdbc.sql(CLAIM_DUE).param("limit", limit).query(MAPPER).list();
    }

    /**
     * Record progress. The cursor advances only past records we actually emitted,
     * so a crash mid-batch re-fetches rather than skipping — and the dedupe key
     * makes that overlap harmless.
     */
    public void advance(String id, String cursor, int consecutiveEmpty, Instant nextPollAt) {
        jdbc.sql(ADVANCE)
                .param("id", id)
                .param("cursor", cursor)
                .param("consecutiveEmpty", consecutiveEmpty)
                .param("nextPollAt", java.sql.Timestamp.from(nextPollAt))
                .update();
    }

    /** After a failed fetch: try again later, from the same place. */
    public void defer(String id, Duration delay) {
        jdbc.sql(DEFER)
                .param("id", id)
                .param("nextPollAt", java.sql.Timestamp.from(Instant.now().plus(delay)))
                .update();
    }

    private static final RowMapper<PollSource> MAPPER = (ResultSet row, int index) -> mapRow(row);

    private static PollSource mapRow(ResultSet row) throws SQLException {
        return new PollSource(
                row.getString("id"),
                row.getString("account_id"),
                row.getString("workflow_id"),
                row.getString("workflow_version_id"),
                row.getString("capability_ref"),
                row.getString("connection_id"),
                row.getString("cursor"),
                row.getInt("interval_sec"),
                row.getInt("consecutive_empty"),
                row.getString("dedupe_key_path"),
                row.getString("case_key_path"));
    }
}
