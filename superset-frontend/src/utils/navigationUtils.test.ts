/**
 * Licensed to the Apache Software Foundation (ASF) under one
 * or more contributor license agreements.  See the NOTICE file
 * distributed with this work for additional information
 * regarding copyright ownership.  The ASF licenses this file
 * to you under the Apache License, Version 2.0 (the
 * "License"); you may not use this file except in compliance
 * with the License.  You may obtain a copy of the License at
 *
 *   http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing,
 * software distributed under the License is distributed on an
 * "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY
 * KIND, either express or implied.  See the License for the
 * specific language governing permissions and limitations
 * under the License.
 */

import { navigateTo, navigateWithState } from './navigationUtils';

beforeEach(() => {
  document.body.innerHTML = '';
  jest.resetModules();
});

afterEach(() => {
  jest.restoreAllMocks();
});

test('navigateTo sets window.location.href by default', () => {
  const hrefSetter = jest.fn();
  Object.defineProperty(window, 'location', {
    value: { href: '', assign: jest.fn(), open: jest.fn() },
    writable: true,
  });
  navigateTo('/dashboard/1');
  expect(window.location.href).toBe('/dashboard/1');
});

test('navigateTo with newWindow opens a new window', () => {
  const openSpy = jest.spyOn(window, 'open').mockImplementation(() => null);
  navigateTo('/chart/5', { newWindow: true });
  expect(openSpy).toHaveBeenCalledWith(
    '/chart/5',
    '_blank',
    'noopener noreferrer',
  );
});

test('navigateTo with assign calls window.location.assign', () => {
  const assignMock = jest.fn();
  Object.defineProperty(window, 'location', {
    value: { href: '', assign: assignMock },
    writable: true,
  });
  navigateTo('/explore', { assign: true });
  expect(assignMock).toHaveBeenCalledWith('/explore');
});

test('navigateWithState calls pushState by default', () => {
  const pushStateSpy = jest
    .spyOn(window.history, 'pushState')
    .mockImplementation(() => {});
  const state = { from: 'dashboard' };
  navigateWithState('/sqllab', state);
  expect(pushStateSpy).toHaveBeenCalledWith(state, '', '/sqllab');
});

test('navigateWithState calls replaceState with replace option', () => {
  const replaceStateSpy = jest
    .spyOn(window.history, 'replaceState')
    .mockImplementation(() => {});
  const state = { tab: 1 };
  navigateWithState('/sqllab', state, { replace: true });
  expect(replaceStateSpy).toHaveBeenCalledWith(state, '', '/sqllab');
});
