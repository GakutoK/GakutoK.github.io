import test from 'node:test';
import assert from 'node:assert/strict';
import { petalOpacity } from '../src/lib/sakura.ts';

test('the last frame and a frame that overshoots the lifetime stay transparent', () => {
    assert.equal(petalOpacity(3, 3), 0);
    assert.equal(petalOpacity(3.025, 3), 0);
    assert.equal(petalOpacity(4, 3), 0);
});

test('opacity stays within the range Canvas accepts at different frame rates', () => {
    for (const life of [3, 3.7, 5]) {
        for (const fps of [24, 30, 60, 120]) {
            for (let frame = 0; frame <= Math.ceil((life + .1) * fps); frame++) {
                const opacity = petalOpacity(frame / fps, life);
                assert.ok(opacity >= 0 && opacity <= 1, `${frame / fps}: ${opacity}`);
            }
        }
    }
});

test('the final 1.4 seconds fade continuously without becoming brighter again', () => {
    let previous = 1;
    for (let frame = 0; frame <= 85; frame++) {
        const opacity = petalOpacity(3.6 + frame / 60, 5);
        assert.ok(opacity <= previous + 1e-12);
        assert.ok(previous - opacity < .025, 'fade should not jump between frames');
        previous = opacity;
    }
    assert.equal(previous, 0);
});
