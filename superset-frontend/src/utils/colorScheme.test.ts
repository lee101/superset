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

import {
  enforceSharedLabelsColorsArray,
  getColorNamespace,
  getDynamicLabelsColors,
  getSharedLabelsColorMapEntries,
} from './colorScheme';

test('getColorNamespace returns undefined for empty string', () => {
  expect(getColorNamespace('')).toBeUndefined();
});

test('getColorNamespace returns undefined for undefined', () => {
  expect(getColorNamespace(undefined)).toBeUndefined();
});

test('getColorNamespace returns the namespace when provided', () => {
  expect(getColorNamespace('my_namespace')).toBe('my_namespace');
});

test('enforceSharedLabelsColorsArray returns array when given array', () => {
  const arr = ['label1', 'label2'];
  expect(enforceSharedLabelsColorsArray(arr)).toBe(arr);
});

test('enforceSharedLabelsColorsArray returns empty array for object', () => {
  const obj = { label1: '#fff', label2: '#000' };
  expect(enforceSharedLabelsColorsArray(obj)).toEqual([]);
});

test('enforceSharedLabelsColorsArray returns empty array for undefined', () => {
  expect(enforceSharedLabelsColorsArray(undefined)).toEqual([]);
});

test('getSharedLabelsColorMapEntries filters to shared labels only', () => {
  const currentColorMap = {
    labelA: '#ff0000',
    labelB: '#00ff00',
    labelC: '#0000ff',
  };
  const sharedLabels = ['labelA', 'labelC'];
  const result = getSharedLabelsColorMapEntries(currentColorMap, sharedLabels);
  expect(result).toEqual({ labelA: '#ff0000', labelC: '#0000ff' });
});

test('getSharedLabelsColorMapEntries returns empty for no matches', () => {
  const result = getSharedLabelsColorMapEntries(
    { a: '#fff' },
    ['nonexistent'],
  );
  expect(result).toEqual({});
});

test('getDynamicLabelsColors removes custom label colors', () => {
  const fullLabels = { a: '#111', b: '#222', c: '#333' };
  const customLabels = { b: '#custom' };
  const result = getDynamicLabelsColors(fullLabels, customLabels);
  expect(result).toEqual({ a: '#111', c: '#333' });
});

test('getDynamicLabelsColors returns all when no custom labels', () => {
  const fullLabels = { a: '#111', b: '#222' };
  const result = getDynamicLabelsColors(fullLabels);
  expect(result).toEqual({ a: '#111', b: '#222' });
});

test('getDynamicLabelsColors returns empty for empty input', () => {
  expect(getDynamicLabelsColors({})).toEqual({});
});
