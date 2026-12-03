"""Service layer for the Chat module (formerly Digest)."""

import os
import re
import logging
from flask import current_app
from chat.repositories.chat_repository import ChatRepository
from chat.services import link_preview
from chat.services.link_preview import extract_first_url

logger = logging.getLogger(__name__)
_repo = ChatRepository()

# Matches @[Display Name](user_id)
_MENTION_RE = re.compile(r'@\[([^\]]+)\]\((\d+)\)')


def _upload_dir():
    """Local directory link-preview images are re-hosted into — same
    convention as the direct chat image upload (routes.py:upload_image).
    Must be called from the request thread (reads `current_app`); the
    resolved path is what gets passed into the background worker, which
    has no application context of its own."""
    return os.path.join(current_app.static_folder, 'uploads', 'digest')


class ChatService:

    # ── Channels ─────────────────────────────────────────────

    def get_channels(self, user_id, q=None, archived=False):
        return _repo.get_channels(user_id, q=q, archived=archived)

    def get_channel(self, channel_id):
        return _repo.get_channel(channel_id)

    # ── Per-user conversation state (pin / archive / mute) ───

    def set_channel_pinned(self, channel_id, user_id, pinned):
        _repo.set_channel_pinned(channel_id, user_id, pinned)

    def set_channel_archived(self, channel_id, user_id, archived):
        _repo.set_channel_archived(channel_id, user_id, archived)

    def set_channel_muted(self, channel_id, user_id, muted):
        _repo.set_channel_muted(channel_id, user_id, muted)

    def create_channel(self, name, description, channel_type, is_private, created_by, targets=None, notify_mode='all'):
        channel = _repo.create_channel(name, description, channel_type, is_private, created_by, notify_mode=notify_mode)
        if channel:
            _repo.add_member(channel['id'], created_by, 'admin')
            if targets:
                _repo.set_channel_targets(channel['id'], targets)
                _repo.sync_members_from_targets(channel['id'])
            logger.info(f'Channel created: {channel["id"]} by user {created_by}')
        return channel

    def update_channel(self, channel_id, name, description):
        return _repo.update_channel(channel_id, name, description)

    def delete_channel(self, channel_id):
        return _repo.delete_channel(channel_id)

    # ── Members ──────────────────────────────────────────────

    def get_channel_members(self, channel_id):
        return _repo.get_channel_members(channel_id)

    def add_member(self, channel_id, user_id, role='member'):
        return _repo.add_member(channel_id, user_id, role)

    def remove_member(self, channel_id, user_id):
        return _repo.remove_member(channel_id, user_id)

    def set_member_role(self, channel_id, user_id, role):
        return _repo.set_member_role(channel_id, user_id, role)

    def search_users(self, query):
        return _repo.search_users(query)

    def open_direct(self, initiator_id, other_id):
        """Create-or-get the 1:1 DM channel between the two users.
        Raises ValueError (self-DM) or LookupError (unknown/invisible target)."""
        if int(other_id) == int(initiator_id):
            raise ValueError('cannot_dm_self')
        if _repo.get_active_user(other_id) is None:
            raise LookupError('user_not_found')
        return _repo.create_or_get_direct(initiator_id, other_id)

    def can_access_channel(self, channel_id, user_id):
        channel = _repo.get_channel(channel_id)
        if not channel:
            return False
        if not channel['is_private']:
            return True
        return _repo.is_member(channel_id, user_id)

    def can_access_post(self, post_id, user_id):
        """Whether the user may read/react to a post — gated by its channel.
        False if the post is missing. Used by the post-id scoped routes."""
        post = _repo.get_post(post_id)
        if not post:
            return False
        return self.can_access_channel(post['channel_id'], user_id)

    def can_access_poll(self, poll_id, user_id):
        """Whether the user may read/vote on a poll — gated by its channel.
        False if the poll is missing. Used by the poll-id scoped routes."""
        channel_id = _repo.channel_id_for_poll(poll_id)
        if channel_id is None:
            return False
        return self.can_access_channel(channel_id, user_id)

    def is_admin_or_moderator(self, channel_id, user_id):
        members = _repo.get_channel_members(channel_id)
        for m in members:
            if m['user_id'] == user_id and m['role'] in ('admin', 'moderator'):
                return True
        return False

    def can_post(self, channel_id, user_id):
        """Whether the user may create posts in a channel. Announcement channels
        and channels with member posting disabled are admin/moderator-only;
        every other channel is open to any member who can access it."""
        channel = _repo.get_channel(channel_id)
        if not channel:
            return False
        locked = channel.get('type') == 'announcement' or channel.get('allow_member_posts') is False
        if not locked:
            return True
        return self.is_admin_or_moderator(channel_id, user_id)

    def is_direct(self, channel_id):
        """True iff the channel exists and is a 1:1 direct message."""
        channel = _repo.get_channel(channel_id)
        return bool(channel and channel.get('is_direct'))

    # ── Channel Targets ──────────────────────────────────────

    def get_channel_targets(self, channel_id):
        return _repo.get_channel_targets(channel_id)

    def update_channel_targets(self, channel_id, targets):
        _repo.set_channel_targets(channel_id, targets)
        _repo.sync_members_from_targets(channel_id)

    # ── Channel Settings ─────────────────────────────────────

    def update_channel_settings(self, channel_id, settings):
        if 'forced_channels' in settings:
            forced = settings['forced_channels']
            if not isinstance(forced, list) or not all(isinstance(x, str) for x in forced):
                raise ValueError('invalid forced_channels')
            if not set(forced) <= {'in_app', 'push', 'email', 'sms'}:
                raise ValueError('invalid forced_channels')
        return _repo.update_channel_settings(channel_id, settings)

    def clear_channel_history(self, channel_id):
        return _repo.clear_channel_history(channel_id)

    # ── Posts ────────────────────────────────────────────────

    def get_posts(self, channel_id, limit=50, offset=0, parent_id=None):
        posts = _repo.get_posts(channel_id, limit, offset, parent_id)
        for post in posts:
            post['reactions'] = _repo.get_reactions(post['id'])
            if post['type'] == 'poll':
                post['poll'] = _repo.get_poll(post['id'])
        return posts

    def get_post(self, post_id):
        post = _repo.get_post(post_id)
        if post:
            post['reactions'] = _repo.get_reactions(post_id)
            if post['type'] == 'poll':
                post['poll'] = _repo.get_poll(post_id)
        return post

    def create_post(self, channel_id, user_id, content, post_type='post',
                    parent_id=None, reply_to_id=None, poll_data=None,
                    author_name=None):
        post = _repo.create_post(channel_id, user_id, content, post_type, parent_id, reply_to_id)
        if post and post_type == 'poll' and poll_data:
            _repo.create_poll(
                post['id'],
                poll_data['question'],
                poll_data['options'],
                poll_data.get('is_multiple_choice', False),
                poll_data.get('closes_at'),
            )
        logger.info(f'Post created: {post["id"]} in channel {channel_id} by user {user_id}')

        # Send notifications (non-blocking)
        if post:
            try:
                self._notify_post(post, channel_id, user_id, content, post_type,
                                  author_name or 'Someone', poll_data)
            except Exception as e:
                logger.error(f'Post notification failed: {e}')

        # Resolve a link preview in the background (non-blocking)
        if post:
            try:
                if extract_first_url(content):
                    link_preview.schedule_preview(post['id'], content, _upload_dir())
            except Exception as e:
                logger.error(f'Link preview scheduling failed: {e}')

        return post

    def _notify_post(self, post, channel_id, user_id, content, post_type,
                     author_name, poll_data):
        """Send push + in-app notifications for a new post."""
        from core.notifications.notify import notify_with_push

        channel = _repo.get_channel(channel_id)
        if not channel:
            return

        # Forced-delivery channels bypass mute/notify_mode/post-type branching
        # entirely — forcing wins, so this check runs BEFORE the mute return.
        forced = set(channel.get('forced_channels') or [])
        if forced:
            push_data = {'channel_id': str(channel_id), 'type': 'digest'}
            targets = set(_repo.get_active_channel_member_ids(channel_id)) - {user_id}
            if targets:
                notify_with_push(
                    list(targets),
                    (author_name if channel.get('is_direct') else f'#{channel["name"]}'),
                    message=f'{author_name}: {content[:120]}',
                    link=f'/app/digest?channel={channel_id}',
                    entity_type='digest_post', entity_id=post['id'],
                    push_data=push_data,
                    category='chat',
                    force_channels=forced,
                )
            return

        notify_mode = channel.get('notify_mode', 'all')
        if notify_mode == 'mute':
            return

        channel_name = channel['name']
        is_direct = bool(channel.get('is_direct'))
        # For a DM the channel has no name — title notifications with the sender.
        label = author_name if is_direct else f'#{channel_name}'
        members = _repo.get_channel_members(channel_id)
        member_ids = {m['user_id'] for m in members}
        push_data = {'channel_id': str(channel_id), 'type': 'digest'}

        notified_ids = set()

        # 1. Announcement channels → notify all members (only in 'all' mode)
        if notify_mode == 'all' and channel['type'] == 'announcement':
            targets = member_ids - {user_id}
            if targets:
                notify_with_push(
                    list(targets),
                    (author_name if is_direct else f'📢 {channel_name}'),
                    message=f'{author_name}: {content[:120]}',
                    link=f'/app/digest?channel={channel_id}',
                    entity_type='digest_post', entity_id=post['id'],
                    push_data=push_data,
                    category='chat',
                )
                notified_ids.update(targets)

        # 2. Polls → notify all members (always, except mute which is handled above)
        if post_type == 'poll':
            question = poll_data['question'] if poll_data else content
            targets = member_ids - {user_id} - notified_ids
            if targets:
                notify_with_push(
                    list(targets),
                    (author_name if is_direct else f'📊 New poll in #{channel_name}'),
                    message=f'{author_name}: {question[:120]}',
                    link=f'/app/digest?channel={channel_id}',
                    entity_type='digest_poll', entity_id=post['id'],
                    push_data=push_data,
                    category='chat',
                )
                notified_ids.update(targets)

        # 3. @mentions → notify mentioned users
        mentioned_ids = self._extract_mention_ids(content)
        if mentioned_ids:
            # Only notify channel members who haven't been notified yet
            targets = (set(mentioned_ids) & member_ids) - {user_id} - notified_ids
            if targets:
                notify_with_push(
                    list(targets),
                    (author_name if is_direct else f'{author_name} mentioned you in #{channel_name}'),
                    message=content[:120],
                    link=f'/app/digest?channel={channel_id}',
                    entity_type='digest_mention', entity_id=post['id'],
                    push_data=push_data,
                    category='chat',
                )
                notified_ids.update(targets)

        # 4. Regular posts → notify all members (only in 'all' mode, if nobody was notified yet)
        if notify_mode == 'all' and channel['type'] != 'announcement' and post_type != 'poll' and not notified_ids:
            targets = member_ids - {user_id}
            if targets:
                notify_with_push(
                    list(targets),
                    label,
                    message=f'{author_name}: {content[:120]}',
                    link=f'/app/digest?channel={channel_id}',
                    entity_type='digest_post', entity_id=post['id'],
                    push_data=push_data,
                    category='chat',
                )
                notified_ids.update(targets)

        # 5. Replies → notify the original post author
        parent_id = post.get('parent_id')
        if parent_id:
            parent_post = _repo.get_post(parent_id)
            if parent_post and parent_post['user_id'] != user_id:
                reply_target = {parent_post['user_id']} - notified_ids
                if reply_target:
                    notify_with_push(
                        list(reply_target),
                        (author_name if is_direct else f'{author_name} replied to your post in #{channel_name}'),
                        message=content[:120],
                        link=f'/app/digest?channel={channel_id}&parent={parent_id}',
                        entity_type='digest_reply', entity_id=post['id'],
                        push_data=push_data,
                        category='chat',
                    )

    @staticmethod
    def _extract_mention_ids(content):
        """Extract user IDs from @[Name](id) patterns in content."""
        if not content:
            return []
        return [int(m.group(2)) for m in _MENTION_RE.finditer(content)]

    def update_post(self, post_id, content, user_id):
        post = _repo.get_post(post_id)
        if not post or post['user_id'] != user_id:
            return None
        updated = _repo.update_post(post_id, content)

        # Re-resolve the link preview in the background (non-blocking).
        # Unconditional: the worker itself clears a stale preview when the
        # edited content no longer contains a URL.
        if updated:
            try:
                link_preview.schedule_preview(post_id, content, _upload_dir())
            except Exception as e:
                logger.error(f'Link preview scheduling failed: {e}')

        return updated

    def delete_post(self, post_id, user_id):
        post = _repo.get_post(post_id)
        if not post or post['user_id'] != user_id:
            return False
        _repo.delete_post(post_id)
        return True

    def toggle_pin(self, post_id):
        return _repo.toggle_pin(post_id)

    # ── Reactions ────────────────────────────────────────────

    def toggle_reaction(self, post_id, user_id, emoji):
        return _repo.toggle_reaction(post_id, user_id, emoji)

    # ── Polls ────────────────────────────────────────────────

    def get_poll(self, post_id, user_id=None):
        poll = _repo.get_poll(post_id)
        if poll and user_id:
            votes = _repo.get_user_votes(poll['id'], user_id)
            poll['user_votes'] = [v['option_id'] for v in votes]
        return poll

    def vote(self, poll_id, option_id, user_id):
        return _repo.vote(poll_id, option_id, user_id)

    def unvote(self, poll_id, option_id, user_id):
        return _repo.unvote(poll_id, option_id, user_id)

    # ── Read Status ──────────────────────────────────────────

    def mark_read(self, channel_id, user_id, post_id):
        return _repo.mark_read(channel_id, user_id, post_id)

    def get_unread_counts(self, user_id):
        return _repo.get_unread_counts(user_id)
