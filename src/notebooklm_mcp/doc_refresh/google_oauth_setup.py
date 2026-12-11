"""Explicit operator setup only; no automatic consent or credential repair."""
from __future__ import annotations

import argparse
import hmac
import json
from pathlib import Path
import sys

from .google_keychain import KeychainStore, KeychainError, KEYCHAIN_ERROR_CODES
from .google_oauth import OAuthClient, OAuthError, StoredGrant, ERROR_CODES, _picker_file_id
from .oauth_loopback import (get_authorization_code, get_file_authorization_code,
                            get_folder_authorization_code, LoopbackError)
from .google_docs_transport import TransportError
from .original_setup_transport import GoogleOriginalSetupTransport
from .publication_credentials import (ProviderError, PROVIDER_CODES, check_grant, load_config,
                                      load_desktop_client)


class _PersistenceUnknown(Exception):
    """A credential write was attempted; no rollback or automatic retry."""


def _select_one(config, object_id: str, *, folder=False) -> int:
    _picker_file_id(object_id)
    kind = 'folder' if folder else 'file'
    if folder:
        # load_config(setup=True) only accepts the dedicated setup:<source-key> namespace.
        pins = list(config.destinations.values())
        if (len(pins) != 1 or pins[0].document_id != object_id or object_id == 'root'
                or pins[0].parent_id == object_id):
            raise ProviderError('destination_mismatch')
        destination = pins[0]
    store = KeychainStore(config.selection)
    previous = store.read(interactive=False)
    previous_grant = StoredGrant.parse(previous)
    check_grant(config, previous_grant)
    client = previous_grant.client
    if not client.client_secret:
        raise ProviderError('grant_invalid')
    if folder:
        code, redirect_uri, verifier = get_folder_authorization_code(client, folder_id=object_id)
    else:
        code, redirect_uri, verifier = get_file_authorization_code(client, file_id=object_id)
    with OAuthClient() as oauth:
        received = oauth.exchange_code(client, code, redirect_uri, verifier, config.email)
    if not isinstance(received, StoredGrant):
        raise ProviderError('grant_invalid')
    grant = StoredGrant.parse(received.serialize())
    check_grant(config, grant)
    if grant.client != client or grant.account != previous_grant.account:
        raise ProviderError('grant_mismatch')
    if folder:
        # UI filters are not authorization evidence. Check the candidate grant on
        # the actual pinned folder before offering to persist any credential change.
        with OAuthClient() as oauth:
            lease = oauth.refresh(grant)
        with GoogleOriginalSetupTransport(lease, grant.account, destination) as inspector:
            inspector.verify_folder()
    print(json.dumps({'status': f'{kind}_selection_received_not_stored',
                      'email': grant.account.email_address,
                      'permission_id': grant.account.permission_id,
                      'client_id': grant.client.client_id, f'{kind}_id': object_id}))
    answer = input(f'To update this existing grant, type the displayed email and {kind} ID separated by one space: ')
    if answer != grant.account.email_address + ' ' + object_id:
        print('Selection grant not stored; Google-side consent is not rolled back', file=sys.stderr)
        return 1
    payload = grant.serialize()
    try:
        store.update(previous, payload, interactive=False)
    except KeychainError as error:
        if error.code == 'conflict':
            raise
        raise _PersistenceUnknown() from None
    except (Exception, KeyboardInterrupt):
        raise _PersistenceUnknown() from None
    try:
        if not hmac.compare_digest(store.read(interactive=False), payload):
            raise _PersistenceUnknown()
    except (Exception, KeyboardInterrupt):
        raise _PersistenceUnknown() from None
    print(json.dumps({'status': f'{kind}_selection_grant_stored',
                      'email': grant.account.email_address, f'{kind}_id': object_id,
                      'next': ('No creation or publication performed' if folder else
                               'Separately authorize native file verification; no publication performed')}))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('diagnose', 'enroll', 'renew', 'select-file', 'select-folder'))
    parser.add_argument('--config', required=True, type=Path,
                        help='Explicit nonsecret publisher configuration')
    parser.add_argument('--client-config', type=Path,
                        help='Setup only: private downloaded Desktop OAuth client JSON')
    parser.add_argument('--file-id', help='select-file only: exact one existing Drive file')
    parser.add_argument('--folder-id', action='append', help='select-folder only: exact folder from its setup config')
    args = parser.parse_args(argv)
    if args.folder_id is not None and args.mode != 'select-folder':
        parser.error('--folder-id is only for select-folder')
    if args.mode == 'select-folder':
        if (not args.folder_id or len(args.folder_id) != 1 or args.file_id is not None
                or args.client_config is not None):
            parser.error('select-folder requires --folder-id and forbids --file-id and --client-config')
    elif args.mode == 'select-file':
        if args.client_config or args.file_id is None:
            parser.error('select-file requires --file-id and forbids --client-config')
    elif args.file_id is not None:
        parser.error('--file-id is only for select-file')
    elif (args.mode == 'diagnose') == bool(args.client_config):
        parser.error('enroll/renew require --client-config; diagnose forbids it')
    failure = None
    try:
        if args.mode == 'select-folder':
            folder_id = _picker_file_id(args.folder_id[0])
            cfg = load_config(args.config, live=True, setup=True)
            return _select_one(cfg, folder_id, folder=True)
        if args.mode == 'select-file':
            _picker_file_id(args.file_id)
        config = load_config(args.config, live=args.mode == 'select-file')
        if args.mode == 'select-file':
            return _select_one(config, args.file_id)
        if args.mode == 'diagnose':
            print(json.dumps({'status': 'configuration_valid', 'credential_access': False,
                              'account_pinned': config.permission_id is not None,
                              'destination_count': len(config.destinations)}))
            return 0
        client = load_desktop_client(args.client_config)
        if client.client_id != config.client_id:
            raise ProviderError('grant_mismatch')
        store = KeychainStore(config.selection)
        previous = previous_grant = None
        if args.mode == 'renew':
            previous = store.read(interactive=True)
            previous_grant = StoredGrant.parse(previous)
            check_grant(config, previous_grant, require_pin=False)
        code, redirect_uri, verifier = get_authorization_code(client)
        with OAuthClient() as oauth:
            grant = oauth.exchange_code(client, code, redirect_uri, verifier, config.email)
        check_grant(config, grant, require_pin=False)
        if previous_grant is not None and grant.account != previous_grant.account:
            raise ProviderError('grant_mismatch')
        print(json.dumps({'status': 'consent_received_not_stored',
                          'email': grant.account.email_address,
                          'permission_id': grant.account.permission_id,
                          'client_id': grant.client.client_id}))
        answer = input('To store this grant, type the displayed email address: ')
        if answer != grant.account.email_address:
            print('Enrollment cancelled; grant not stored', file=sys.stderr)
            return 1
        if previous is None:
            store.create(grant.serialize(), interactive=True)
        else:
            store.update(previous, grant.serialize(), interactive=True)
        print(json.dumps({'status': 'grant_stored', 'email': grant.account.email_address,
                          'permission_id': grant.account.permission_id,
                          'next': 'Pin this permission_id in config before publication'}))
        return 0
    except ProviderError as error:
        failure = 'configuration_' + error.code if error.code in PROVIDER_CODES else 'configuration_invalid'
    except KeychainError as error:
        failure = 'keychain_' + error.code if error.code in KEYCHAIN_ERROR_CODES else 'keychain_unavailable'
    except OAuthError as error:
        failure = 'oauth_' + error.code if error.code in ERROR_CODES else 'oauth_failed'
    except TransportError as error:
        failure = 'folder_verification_' + error.code
    except LoopbackError as error:
        failure = error.code if args.mode in ('select-file', 'select-folder') else 'consent_callback_failed'
    except _PersistenceUnknown:
        failure = 'credential_persistence_unknown'
    except (KeyboardInterrupt, EOFError):
        failure = 'oauth_setup_cancelled'
    except Exception:
        failure = 'oauth_setup_failed'
    # No raw exception, callback URL, code, client secret or token is printed.
    print(failure, file=sys.stderr)
    return 130 if failure == 'oauth_setup_cancelled' else 1


if __name__ == '__main__':
    raise SystemExit(main())
