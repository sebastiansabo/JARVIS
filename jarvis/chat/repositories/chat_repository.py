"""Repository for the Chat module — channels, posts, reactions, polls.

Note: the underlying DB tables intentionally remain `digest_*` (table rename
deferred to a dedicated migration); only the code layer is renamed to Chat.
"""

from psycopg2.extras import Json

from core.base_repository import BaseRepository
from core.organization.ghost import ghost_exclude_clause


class ChatRepository(BaseRepository):

    # ── Channels ─────────────────────────────────────────────

    def get_channels(self, user_id, q=None, archived=False):
        """Channels the user can see, enriched for the messenger conversation list:
        member/post/unread counts, a `last_message` preview (content/type/author/time),
        and the caller's per-conversation state (pinned/archived/muted). Ordered
        pinned-first, then by most-recent activity. Filters by search term `q`
        (channel name or last-message content) and archived-vs-active (per-user)."""
        return self.query_all('''
            SELECT c.*, u.name AS created_by_name,
                   mem.pinned_at, mem.archived_at, COALESCE(mem.muted, FALSE) AS muted,
                   (SELECT COUNT(*) FROM digest_channel_members WHERE channel_id = c.id) AS member_count,
                   (SELECT COUNT(*) FROM digest_posts WHERE channel_id = c.id AND deleted_at IS NULL) AS post_count,
                   COALESCE(
                       (SELECT COUNT(*) FROM digest_posts p
                        WHERE p.channel_id = c.id AND p.deleted_at IS NULL
                          AND p.id > COALESCE(
                              (SELECT last_read_post_id FROM digest_read_status
                               WHERE channel_id = c.id AND user_id = %(uid)s), 0
                          )
                       ), 0
                   ) AS unread_count,
                   lm.content AS last_message_content,
                   lm.type AS last_message_type,
                   lm.created_at AS last_message_at,
                   lmu.name AS last_message_author
                   ,cp.user_id AS counterpart_user_id, cpu.name AS counterpart_name
            FROM digest_channels c
            LEFT JOIN users u ON u.id = c.created_by
            LEFT JOIN digest_channel_members mem
                   ON mem.channel_id = c.id AND mem.user_id = %(uid)s
            LEFT JOIN LATERAL (
                SELECT LEFT(p.content, 140) AS content, p.type, p.created_at, p.user_id
                FROM digest_posts p
                WHERE p.channel_id = c.id AND p.deleted_at IS NULL AND p.parent_id IS NULL
                ORDER BY p.created_at DESC
                LIMIT 1
            ) lm ON TRUE
            LEFT JOIN users lmu ON lmu.id = lm.user_id
            LEFT JOIN LATERAL (
                SELECT m2.user_id FROM digest_channel_members m2
                WHERE m2.channel_id = c.id AND m2.user_id <> %(uid)s
                ORDER BY m2.user_id LIMIT 1
            ) cp ON c.is_direct
            LEFT JOIN users cpu ON cpu.id = cp.user_id
            WHERE c.deleted_at IS NULL
              AND (c.is_private = FALSE OR mem.user_id IS NOT NULL)
              AND (%(archived)s = (mem.archived_at IS NOT NULL))
              AND (%(q)s IS NULL OR c.name ILIKE %(qlike)s OR lm.content ILIKE %(qlike)s
                   OR (c.is_direct AND cpu.name ILIKE %(qlike)s))
            ORDER BY (mem.pinned_at IS NOT NULL) DESC, mem.pinned_at DESC,
                     COALESCE(lm.created_at, c.created_at) DESC
        ''', {
            'uid': user_id,
            'archived': bool(archived),
            'q': q or None,
            'qlike': f'%{q}%' if q else None,
        })

    def get_channel(self, channel_id):
        return self.query_one('''
            SELECT c.*, u.name AS created_by_name
            FROM digest_channels c
            LEFT JOIN users u ON u.id = c.created_by
            WHERE c.id = %s AND c.deleted_at IS NULL
        ''', (channel_id,))

    # ── Per-user conversation state (pin / archive / mute) ───
    # Operates on the caller's digest_channel_members row; a no-op for public
    # channels the user hasn't joined (they have no member row yet).

    def set_channel_pinned(self, channel_id, user_id, pinned):
        ts = 'CURRENT_TIMESTAMP' if pinned else 'NULL'
        self.execute(
            f"UPDATE digest_channel_members SET pinned_at = {ts} "
            "WHERE channel_id = %s AND user_id = %s",
            (channel_id, user_id))

    def set_channel_archived(self, channel_id, user_id, archived):
        ts = 'CURRENT_TIMESTAMP' if archived else 'NULL'
        self.execute(
            f"UPDATE digest_channel_members SET archived_at = {ts} "
            "WHERE channel_id = %s AND user_id = %s",
            (channel_id, user_id))

    def set_channel_muted(self, channel_id, user_id, muted):
        self.execute(
            "UPDATE digest_channel_members SET muted = %s "
            "WHERE channel_id = %s AND user_id = %s",
            (bool(muted), channel_id, user_id))

    def create_channel(self, name, description, channel_type, is_private, created_by, notify_mode='all'):
        return self.execute('''
            INSERT INTO digest_channels (name, description, type, is_private, created_by, notify_mode)
            VALUES (%s, %s, %s, %s, %s, %s) RETURNING *
        ''', (name, description, channel_type, is_private, created_by, notify_mode), returning=True)

    def create_or_get_direct(self, initiator_id, other_id):
        """Return the DM channel for the unordered pair, creating it (with both
        members) if absent. Race-safe via the partial unique index on dm_key."""
        a, b = sorted((int(initiator_id), int(other_id)))
        dm_key = f'{a}:{b}'
        row = self.execute('''
            INSERT INTO digest_channels (name, type, is_private, is_direct, dm_key, created_by)
            VALUES ('', 'general', TRUE, TRUE, %s, %s)
            ON CONFLICT (dm_key) WHERE is_direct DO NOTHING
            RETURNING *
        ''', (dm_key, initiator_id), returning=True)
        if row is None:
            return self.query_one(
                'SELECT * FROM digest_channels WHERE dm_key = %s AND is_direct', (dm_key,))
        self.add_member(row['id'], a, 'member')
        self.add_member(row['id'], b, 'member')
        return row

    def update_channel(self, channel_id, name, description):
        return self.execute('''
            UPDATE digest_channels SET name = %s, description = %s, updated_at = CURRENT_TIMESTAMP
            WHERE id = %s AND deleted_at IS NULL RETURNING *
        ''', (name, description, channel_id), returning=True)

    def delete_channel(self, channel_id):
        return self.execute('''
            UPDATE digest_channels SET deleted_at = CURRENT_TIMESTAMP WHERE id = %s
        ''', (channel_id,))

    # ── Channel Members ──────────────────────────────────────

    def get_channel_members(self, channel_id):
        return self.query_all('''
            SELECT m.*, u.name AS user_name, u.email AS user_email
            FROM digest_channel_members m
            JOIN users u ON u.id = m.user_id
            WHERE m.channel_id = %s
            ORDER BY m.role DESC, u.name
        ''', (channel_id,))

    def add_member(self, channel_id, user_id, role='member'):
        return self.execute('''
            INSERT INTO digest_channel_members (channel_id, user_id, role)
            VALUES (%s, %s, %s)
            ON CONFLICT (channel_id, user_id) DO NOTHING
            RETURNING *
        ''', (channel_id, user_id, role), returning=True)

    def remove_member(self, channel_id, user_id):
        return self.execute('''
            DELETE FROM digest_channel_members WHERE channel_id = %s AND user_id = %s
        ''', (channel_id, user_id))

    def get_active_channel_member_ids(self, channel_id):
        """user_ids of active, non-ghost members — the forced-delivery
        broadcast audience (bypasses mute/notify_mode/post-type branching)."""
        rows = self.query_all('''
            SELECT m.user_id FROM digest_channel_members m
            JOIN users u ON u.id = m.user_id
            WHERE m.channel_id = %s AND u.is_active AND NOT COALESCE(u.is_ghost, FALSE)
        ''', (channel_id,))
        return [r['user_id'] for r in rows]

    def is_member(self, channel_id, user_id):
        row = self.query_one('''
            SELECT 1 FROM digest_channel_members WHERE channel_id = %s AND user_id = %s
        ''', (channel_id, user_id))
        return row is not None

    def add_all_active_users(self, channel_id):
        """Add all active users as members of a channel (ghosts force-hidden —
        bulk enrollment, not a self-directed action)."""
        gfrag, gargs = ghost_exclude_clause('id', viewer_id=None)
        return self.execute(f'''
            INSERT INTO digest_channel_members (channel_id, user_id, role)
            SELECT %s, id, 'member' FROM users WHERE is_active = TRUE{gfrag}
            ON CONFLICT (channel_id, user_id) DO NOTHING
        ''', (channel_id, *gargs))

    def set_member_role(self, channel_id, user_id, role):
        return self.execute('''
            UPDATE digest_channel_members SET role = %s
            WHERE channel_id = %s AND user_id = %s
        ''', (role, channel_id, user_id))

    def search_users(self, query, limit=20):
        """Search active users by name or email for invite/@mention (directory
        read surface — context viewer; a ghost-visible super-admin still finds
        ghosts here)."""
        like = f'%{query}%'
        gfrag, gargs = ghost_exclude_clause('id')
        return self.query_all(f'''
            SELECT id, name, email, department, company
            FROM users WHERE is_active = TRUE
              AND (name ILIKE %s OR email ILIKE %s){gfrag}
            ORDER BY name LIMIT %s
        ''', (like, like, *gargs, limit))

    def get_active_user(self, user_id):
        """Active user visible to the caller (ghost-aware, like the directory).
        Returns {id, name} or None — used to validate a DM target."""
        gfrag, gargs = ghost_exclude_clause('id')
        return self.query_one(
            f'SELECT id, name FROM users WHERE id = %s AND is_active = TRUE{gfrag}',
            (user_id, *gargs))

    # ── Channel Targets (Level-based audience) ────────────

    def get_channel_targets(self, channel_id):
        return self.query_all('''
            SELECT t.*,
                   sn.name AS node_name, sn.level AS node_level, sn.company_id AS node_company_id,
                   c.company AS company_name
            FROM digest_channel_targets t
            LEFT JOIN structure_nodes sn ON sn.id = t.node_id
            LEFT JOIN companies c ON c.id = COALESCE(t.company_id, sn.company_id)
            WHERE t.channel_id = %s
            ORDER BY t.id
        ''', (channel_id,))

    def set_channel_targets(self, channel_id, targets):
        """Replace all targets for a channel. targets = list of {target_type, company_id?, node_id?}"""
        def _work(cursor):
            cursor.execute('DELETE FROM digest_channel_targets WHERE channel_id = %s', (channel_id,))
            for t in targets:
                cursor.execute('''
                    INSERT INTO digest_channel_targets (channel_id, target_type, company_id, node_id)
                    VALUES (%s, %s, %s, %s)
                ''', (channel_id, t['target_type'], t.get('company_id'), t.get('node_id')))
        self.execute_many(_work)

    def sync_members_from_targets(self, channel_id):
        """Resolve target nodes/companies into users and sync channel members.
        Keeps existing admins/moderators. Adds new members, removes old non-admin ones."""
        targets = self.get_channel_targets(channel_id)
        if not targets:
            return

        # Enrollment / target-materialization body — force-hide ghosts
        # regardless of who triggered the sync (viewer_id=None), for every
        # target-resolution branch (all/company/node all auto-add users).
        user_ids = set()
        for t in targets:
            if t['target_type'] == 'all':
                # All active users
                gfrag, gargs = ghost_exclude_clause('id', viewer_id=None)
                rows = self.query_all(f'SELECT id FROM users WHERE is_active = TRUE{gfrag}', tuple(gargs))
                user_ids.update(r['id'] for r in rows)
            elif t['target_type'] == 'company':
                # L0: company responsables + all structure node members under this company
                gfrag, gargs = ghost_exclude_clause('user_id', viewer_id=None)
                rows = self.query_all(f'''
                    SELECT user_id FROM company_responsables WHERE company_id = %s{gfrag}
                    UNION
                    SELECT snm.user_id FROM structure_node_members snm
                    JOIN structure_nodes sn ON sn.id = snm.node_id
                    WHERE sn.company_id = %s{gfrag}
                ''', (t['company_id'], *gargs, t['company_id'], *gargs))
                user_ids.update(r['user_id'] for r in rows)
            elif t['target_type'] == 'node':
                # All members of this node + all descendant nodes
                gfrag, gargs = ghost_exclude_clause('snm.user_id', viewer_id=None)
                rows = self.query_all(f'''
                    WITH RECURSIVE descendants AS (
                        SELECT id FROM structure_nodes WHERE id = %s
                        UNION ALL
                        SELECT sn.id FROM structure_nodes sn
                        JOIN descendants d ON sn.parent_id = d.id
                    )
                    SELECT DISTINCT snm.user_id
                    FROM descendants d
                    JOIN structure_node_members snm ON snm.node_id = d.id
                    WHERE TRUE{gfrag}
                ''', (t['node_id'], *gargs))
                user_ids.update(r['user_id'] for r in rows)

        if not user_ids:
            return

        # Add new members (preserving existing roles)
        for uid in user_ids:
            self.execute('''
                INSERT INTO digest_channel_members (channel_id, user_id, role)
                VALUES (%s, %s, 'member')
                ON CONFLICT (channel_id, user_id) DO NOTHING
            ''', (channel_id, uid))

    # ── Channel Settings ──────────────────────────────────

    def update_channel_settings(self, channel_id, settings):
        """Update channel settings columns."""
        sets = []
        params = []
        for key in ('allow_member_posts', 'allow_reactions', 'allow_images', 'auto_delete_days', 'notify_mode', 'name', 'description', 'type', 'is_private', 'avatar_url', 'forced_channels'):
            if key in settings:
                sets.append(f'{key} = %s')
                params.append(Json(settings[key]) if key == 'forced_channels' else settings[key])
        if not sets:
            return None
        sets.append('updated_at = CURRENT_TIMESTAMP')
        params.append(channel_id)
        return self.execute(f'''
            UPDATE digest_channels SET {', '.join(sets)}
            WHERE id = %s AND deleted_at IS NULL RETURNING *
        ''', tuple(params), returning=True)

    def clear_channel_history(self, channel_id):
        """Soft-delete all posts in a channel."""
        return self.execute('''
            UPDATE digest_posts SET deleted_at = CURRENT_TIMESTAMP
            WHERE channel_id = %s AND deleted_at IS NULL
        ''', (channel_id,))

    # ── Posts ────────────────────────────────────────────────

    def get_posts(self, channel_id, limit=50, offset=0, parent_id=None):
        """Get top-level posts or replies to a specific parent."""
        if parent_id:
            return self.query_all('''
                SELECT p.*, u.name AS user_name,
                       (SELECT COUNT(*) FROM digest_posts r WHERE r.parent_id = p.id AND r.deleted_at IS NULL) AS reply_count,
                       rp.id AS reply_to_post_id, rp.content AS reply_to_content,
                       ru.name AS reply_to_user_name
                FROM digest_posts p
                JOIN users u ON u.id = p.user_id
                LEFT JOIN digest_posts rp ON rp.id = p.reply_to_id
                LEFT JOIN users ru ON ru.id = rp.user_id
                WHERE p.channel_id = %s AND p.parent_id = %s AND p.deleted_at IS NULL
                ORDER BY p.created_at ASC
                LIMIT %s OFFSET %s
            ''', (channel_id, parent_id, limit, offset))
        return self.query_all('''
            SELECT p.*, u.name AS user_name,
                   (SELECT COUNT(*) FROM digest_posts r WHERE r.parent_id = p.id AND r.deleted_at IS NULL) AS reply_count,
                   rp.id AS reply_to_post_id, rp.content AS reply_to_content,
                   ru.name AS reply_to_user_name
            FROM digest_posts p
            JOIN users u ON u.id = p.user_id
            LEFT JOIN digest_posts rp ON rp.id = p.reply_to_id
            LEFT JOIN users ru ON ru.id = rp.user_id
            WHERE p.channel_id = %s AND p.parent_id IS NULL AND p.deleted_at IS NULL
            ORDER BY p.is_pinned DESC, p.created_at DESC
            LIMIT %s OFFSET %s
        ''', (channel_id, limit, offset))

    def get_post(self, post_id):
        return self.query_one('''
            SELECT p.*, u.name AS user_name
            FROM digest_posts p
            JOIN users u ON u.id = p.user_id
            WHERE p.id = %s AND p.deleted_at IS NULL
        ''', (post_id,))

    def create_post(self, channel_id, user_id, content, post_type='post', parent_id=None, reply_to_id=None):
        return self.execute('''
            INSERT INTO digest_posts (channel_id, user_id, content, type, parent_id, reply_to_id)
            VALUES (%s, %s, %s, %s, %s, %s) RETURNING *
        ''', (channel_id, user_id, content, post_type, parent_id, reply_to_id), returning=True)

    def update_post(self, post_id, content):
        return self.execute('''
            UPDATE digest_posts SET content = %s, updated_at = CURRENT_TIMESTAMP
            WHERE id = %s AND deleted_at IS NULL RETURNING *
        ''', (content, post_id), returning=True)

    def delete_post(self, post_id):
        return self.execute('''
            UPDATE digest_posts SET deleted_at = CURRENT_TIMESTAMP WHERE id = %s
        ''', (post_id,))

    def toggle_pin(self, post_id):
        return self.execute('''
            UPDATE digest_posts SET is_pinned = NOT is_pinned, updated_at = CURRENT_TIMESTAMP
            WHERE id = %s AND deleted_at IS NULL RETURNING *
        ''', (post_id,), returning=True)

    # ── Reactions ────────────────────────────────────────────

    def get_reactions(self, post_id):
        return self.query_all('''
            SELECT r.emoji, COUNT(*) AS count,
                   ARRAY_AGG(u.name ORDER BY r.created_at) AS user_names,
                   ARRAY_AGG(r.user_id ORDER BY r.created_at) AS user_ids
            FROM digest_reactions r
            JOIN users u ON u.id = r.user_id
            WHERE r.post_id = %s
            GROUP BY r.emoji
            ORDER BY MIN(r.created_at)
        ''', (post_id,))

    def toggle_reaction(self, post_id, user_id, emoji):
        """Set the caller's single reaction on a post. A user may hold only ONE
        reaction per post: tapping a new emoji replaces any previous one
        (interchange), and tapping their current emoji clears it (toggle off).
        Returns 'added' or 'removed'."""
        current = self.query_one('''
            SELECT emoji FROM digest_reactions WHERE post_id = %s AND user_id = %s LIMIT 1
        ''', (post_id, user_id))
        # Clear any existing reaction(s) by this user on this post (also normalises
        # legacy rows from when multiple reactions per user were allowed).
        self.execute(
            'DELETE FROM digest_reactions WHERE post_id = %s AND user_id = %s',
            (post_id, user_id))
        if current and current['emoji'] == emoji:
            return 'removed'  # tapped their current reaction → toggle off
        self.execute('''
            INSERT INTO digest_reactions (post_id, user_id, emoji) VALUES (%s, %s, %s)
        ''', (post_id, user_id, emoji))
        return 'added'

    # ── Polls ────────────────────────────────────────────────

    def create_poll(self, post_id, question, options, is_multiple_choice=False, closes_at=None):
        def _work(cursor):
            cursor.execute('''
                INSERT INTO digest_polls (post_id, question, is_multiple_choice, closes_at)
                VALUES (%s, %s, %s, %s) RETURNING *
            ''', (post_id, question, is_multiple_choice, closes_at))
            poll = cursor.fetchone()
            poll_id = poll['id']
            for i, opt in enumerate(options):
                cursor.execute('''
                    INSERT INTO digest_poll_options (poll_id, option_text, sort_order)
                    VALUES (%s, %s, %s)
                ''', (poll_id, opt, i))
            return poll_id
        return self.execute_many(_work)

    def get_poll(self, post_id):
        poll = self.query_one('''
            SELECT * FROM digest_polls WHERE post_id = %s
        ''', (post_id,))
        if not poll:
            return None
        poll['options'] = self.query_all('''
            SELECT o.*, COUNT(v.id) AS vote_count
            FROM digest_poll_options o
            LEFT JOIN digest_poll_votes v ON v.option_id = o.id
            WHERE o.poll_id = %s
            GROUP BY o.id
            ORDER BY o.sort_order
        ''', (poll['id'],))
        poll['total_votes'] = sum(o['vote_count'] for o in poll['options'])
        return poll

    def channel_id_for_poll(self, poll_id):
        """Resolve a poll's channel via its post — for access checks on the
        poll-id scoped vote/unvote routes. Returns the channel_id or None."""
        row = self.query_one('''
            SELECT p.channel_id
            FROM digest_polls pl
            JOIN digest_posts p ON p.id = pl.post_id
            WHERE pl.id = %s AND p.deleted_at IS NULL
        ''', (poll_id,))
        return row['channel_id'] if row else None

    def get_user_votes(self, poll_id, user_id):
        return self.query_all('''
            SELECT option_id FROM digest_poll_votes WHERE poll_id = %s AND user_id = %s
        ''', (poll_id, user_id))

    def vote(self, poll_id, option_id, user_id):
        """Cast a vote. For single-choice, removes previous vote first."""
        poll = self.query_one('SELECT is_multiple_choice FROM digest_polls WHERE id = %s', (poll_id,))
        if not poll:
            return None
        if not poll['is_multiple_choice']:
            self.execute('DELETE FROM digest_poll_votes WHERE poll_id = %s AND user_id = %s', (poll_id, user_id))
        return self.execute('''
            INSERT INTO digest_poll_votes (poll_id, option_id, user_id) VALUES (%s, %s, %s)
            ON CONFLICT (poll_id, option_id, user_id) DO NOTHING
            RETURNING *
        ''', (poll_id, option_id, user_id), returning=True)

    def unvote(self, poll_id, option_id, user_id):
        return self.execute('''
            DELETE FROM digest_poll_votes WHERE poll_id = %s AND option_id = %s AND user_id = %s
        ''', (poll_id, option_id, user_id))

    # ── Read Status ──────────────────────────────────────────

    def mark_read(self, channel_id, user_id, post_id):
        return self.execute('''
            INSERT INTO digest_read_status (channel_id, user_id, last_read_post_id, last_read_at)
            VALUES (%s, %s, %s, CURRENT_TIMESTAMP)
            ON CONFLICT (channel_id, user_id)
            DO UPDATE SET last_read_post_id = GREATEST(digest_read_status.last_read_post_id, EXCLUDED.last_read_post_id),
                          last_read_at = CURRENT_TIMESTAMP
        ''', (channel_id, user_id, post_id))

    def get_unread_counts(self, user_id):
        return self.query_all('''
            SELECT c.id AS channel_id, c.name,
                   COUNT(p.id) AS unread_count
            FROM digest_channels c
            LEFT JOIN digest_read_status rs ON rs.channel_id = c.id AND rs.user_id = %s
            LEFT JOIN digest_posts p ON p.channel_id = c.id
                AND p.deleted_at IS NULL
                AND p.id > COALESCE(rs.last_read_post_id, 0)
            WHERE c.deleted_at IS NULL
              AND (c.is_private = FALSE
                   OR EXISTS (SELECT 1 FROM digest_channel_members m WHERE m.channel_id = c.id AND m.user_id = %s))
            GROUP BY c.id, c.name
            HAVING COUNT(p.id) > 0
        ''', (user_id, user_id))

    # ── Link previews ────────────────────────────────────────

    def get_cached_preview(self, url):
        """Look up a cached Open-Graph preview by URL. Returns {data, fetched_at}
        or None if not cached yet. `data` is NULL for a negative cache entry
        (a prior fetch that found no unfurlable metadata)."""
        return self.query_one('''
            SELECT data, fetched_at FROM digest_link_previews WHERE url = %s
        ''', (url,))

    def upsert_cached_preview(self, url, data):
        """Cache (or refresh) a URL's preview metadata. `data=None` records a
        negative cache entry so we don't re-fetch a known-unfurlable URL."""
        self.execute('''
            INSERT INTO digest_link_previews (url, data, fetched_at)
            VALUES (%s, %s, CURRENT_TIMESTAMP)
            ON CONFLICT (url) DO UPDATE SET data = EXCLUDED.data, fetched_at = CURRENT_TIMESTAMP
        ''', (url, Json(data)))

    def set_post_link_preview(self, post_id, data):
        """Snapshot the resolved preview onto the post so it renders without
        re-fetching. `data=None` clears/omits the preview."""
        self.execute('''
            UPDATE digest_posts SET link_preview = %s WHERE id = %s
        ''', (Json(data), post_id))
