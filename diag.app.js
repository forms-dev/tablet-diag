var __defProp = Object.defineProperty;
var __export = (target, all) => {
  for (var name in all)
    __defProp(target, name, { get: all[name], enumerable: true });
};

// node_modules/@yume-chan/async/esm/promise-resolver.js
var PromiseResolver = class {
  #promise;
  get promise() {
    return this.#promise;
  }
  #resolve;
  #reject;
  #state = "running";
  get state() {
    return this.#state;
  }
  constructor() {
    this.#promise = new Promise((resolve, reject) => {
      this.#resolve = resolve;
      this.#reject = reject;
    });
  }
  resolve = (value) => {
    this.#resolve(value);
    this.#state = "resolved";
  };
  reject = (reason) => {
    this.#reject(reason);
    this.#state = "rejected";
  };
};

// node_modules/@yume-chan/async/esm/async-operation-manager.js
var AsyncOperationManager = class {
  nextId;
  pendingResolvers = /* @__PURE__ */ new Map();
  constructor(startId = 0) {
    this.nextId = startId;
  }
  add() {
    const id = this.nextId++;
    const resolver = new PromiseResolver();
    this.pendingResolvers.set(id, resolver);
    return [id, resolver.promise];
  }
  getResolver(id) {
    if (!this.pendingResolvers.has(id)) {
      return null;
    }
    const resolver = this.pendingResolvers.get(id);
    this.pendingResolvers.delete(id);
    return resolver;
  }
  resolve(id, result) {
    const resolver = this.getResolver(id);
    if (resolver !== null) {
      resolver.resolve(result);
      return true;
    }
    return false;
  }
  reject(id, reason) {
    const resolver = this.getResolver(id);
    if (resolver !== null) {
      resolver.reject(reason);
      return true;
    }
    return false;
  }
};

// node_modules/@yume-chan/async/esm/delay.js
function delay(time) {
  return new Promise((resolve) => {
    globalThis.setTimeout(() => resolve(), time);
  });
}

// node_modules/@yume-chan/async/esm/maybe-promise.js
function isPromiseLike(value) {
  return typeof value === "object" && value !== null && "then" in value;
}

// node_modules/@yume-chan/struct/esm/bipedal.js
function advance(iterator, next) {
  while (true) {
    const { done, value } = iterator.next(next);
    if (done) {
      return value;
    }
    if (isPromiseLike(value)) {
      return value.then((value2) => advance(iterator, { resolved: value2 }), (error) => advance(iterator, { error }));
    }
    next = value;
  }
}
// @__NO_SIDE_EFFECTS__
function bipedal(fn, bindThis) {
  function result(...args) {
    const iterator = fn.call(this, function* (value) {
      if (isPromiseLike(value)) {
        const result2 = yield value;
        if ("resolved" in result2) {
          return result2.resolved;
        } else {
          throw result2.error;
        }
      }
      return value;
    }, ...args);
    return advance(iterator, void 0);
  }
  if (bindThis) {
    return result.bind(bindThis);
  } else {
    return result;
  }
}

// node_modules/@yume-chan/struct/esm/field/serialize.js
function defaultFieldSerializer(serializer) {
  return (source, context) => {
    if ("buffer" in context) {
      const buffer2 = serializer(source, context);
      context.buffer.set(buffer2, context.index);
      return buffer2.length;
    } else {
      return serializer(source, context);
    }
  };
}
function byobFieldSerializer(size, serializer) {
  return (source, context) => {
    if ("buffer" in context) {
      context.index ??= 0;
      serializer(source, context);
      return size;
    } else {
      const buffer2 = new Uint8Array(size);
      serializer(source, {
        buffer: buffer2,
        index: 0,
        littleEndian: context.littleEndian
      });
      return buffer2;
    }
  };
}

// node_modules/@yume-chan/struct/esm/field/factory.js
// @__NO_SIDE_EFFECTS__
function _field(size, type, serialize, deserialize, options) {
  const field2 = {
    size,
    type,
    serialize: type === "default" ? defaultFieldSerializer(serialize) : byobFieldSerializer(size, serialize),
    deserialize: bipedal(deserialize),
    omitInit: options?.omitInit
  };
  if (options?.init) {
    field2.init = options.init;
  }
  return field2;
}
var field = _field;

// node_modules/@yume-chan/struct/esm/buffer.js
var EmptyUint8Array = new Uint8Array(0);
function copyMaybeDifferentLength(dest, source, index, length) {
  if (source.length < length) {
    dest.set(source, index);
    dest.fill(0, index + source.length, index + length);
  } else if (source.length === length) {
    dest.set(source, index);
  } else {
    dest.set(source.subarray(0, length), index);
  }
}
// @__NO_SIDE_EFFECTS__
function buffer(lengthOrField, converter) {
  if (typeof lengthOrField === "number") {
    let serialize;
    let deserialize2;
    let init2;
    if (lengthOrField === 0) {
      serialize = () => {
      };
      if (converter) {
        deserialize2 = function* () {
          return converter.convert(EmptyUint8Array);
        };
      } else {
        deserialize2 = function* () {
          return EmptyUint8Array;
        };
      }
    } else {
      serialize = (value, { buffer: buffer2, index }) => copyMaybeDifferentLength(buffer2, value, index, lengthOrField);
      if (converter) {
        deserialize2 = function* (then, reader) {
          const array = reader.readExactly(lengthOrField);
          return converter.convert(yield* then(array));
        };
        init2 = (value) => converter.back(value);
      } else {
        deserialize2 = function* (_then, reader) {
          const array = reader.readExactly(lengthOrField);
          return array;
        };
      }
    }
    return field(lengthOrField, "byob", serialize, deserialize2, { init: init2 });
  }
  if ((typeof lengthOrField === "object" || typeof lengthOrField === "function") && "serialize" in lengthOrField) {
    let deserialize2;
    let init2;
    if (converter) {
      deserialize2 = function* (then, reader, context) {
        const length = yield* then(lengthOrField.deserialize(reader, context));
        const array = length !== 0 ? reader.readExactly(length) : EmptyUint8Array;
        return converter.convert(yield* then(array));
      };
      init2 = (value) => converter.back(value);
    } else {
      deserialize2 = function* (then, reader, context) {
        const length = yield* then(lengthOrField.deserialize(reader, context));
        const array = length !== 0 ? reader.readExactly(length) : EmptyUint8Array;
        return array;
      };
    }
    return field(lengthOrField.size, "default", (value, { littleEndian }) => {
      if (lengthOrField.type === "default") {
        const lengthBuffer = lengthOrField.serialize(value.length, {
          littleEndian
        });
        if (value.length === 0) {
          return lengthBuffer;
        }
        const result = new Uint8Array(lengthBuffer.length + value.length);
        result.set(lengthBuffer, 0);
        result.set(value, lengthBuffer.length);
        return result;
      } else {
        const result = new Uint8Array(lengthOrField.size + value.length);
        lengthOrField.serialize(value.length, {
          buffer: result,
          index: 0,
          littleEndian
        });
        result.set(value, lengthOrField.size);
        return result;
      }
    }, deserialize2, { init: init2 });
  }
  if (typeof lengthOrField === "string") {
    let deserialize2;
    let init2;
    if (converter) {
      deserialize2 = function* (then, reader, { dependencies }) {
        const length = dependencies[lengthOrField];
        const array = length !== 0 ? reader.readExactly(length) : EmptyUint8Array;
        return converter.convert(yield* then(array));
      };
      init2 = (value, dependencies) => {
        const array = converter.back(value);
        dependencies[lengthOrField] = array.length;
        return array;
      };
    } else {
      deserialize2 = function* (_then, reader, { dependencies }) {
        const length = dependencies[lengthOrField];
        const array = length !== 0 ? reader.readExactly(length) : EmptyUint8Array;
        return array;
      };
      init2 = (value, dependencies) => {
        const array = value;
        dependencies[lengthOrField] = array.length;
        return array;
      };
    }
    return field(0, "default", (source) => source, deserialize2, { init: init2 });
  }
  let deserialize;
  let init;
  if (converter) {
    deserialize = function* (then, reader, { dependencies }) {
      const rawLength = dependencies[lengthOrField.field];
      const length = lengthOrField.convert(rawLength);
      const array = length !== 0 ? reader.readExactly(length) : EmptyUint8Array;
      return converter.convert(yield* then(array));
    };
    init = (value, dependencies) => {
      const array = converter.back(value);
      dependencies[lengthOrField.field] = lengthOrField.back(array.length);
      return array;
    };
  } else {
    deserialize = function* (_then, reader, { dependencies }) {
      const rawLength = dependencies[lengthOrField.field];
      const length = lengthOrField.convert(rawLength);
      const array = length !== 0 ? reader.readExactly(length) : EmptyUint8Array;
      return array;
    };
    init = (value, dependencies) => {
      const array = value;
      dependencies[lengthOrField.field] = lengthOrField.back(array.length);
      return array;
    };
  }
  return field(0, "default", (source) => source, deserialize, { init });
}

// node_modules/@yume-chan/struct/esm/readable.js
var ExactReadableEndedError = class extends Error {
  constructor() {
    super("ExactReadable ended");
  }
};
var Uint8ArrayExactReadable = class {
  #data;
  #position;
  get position() {
    return this.#position;
  }
  constructor(data) {
    this.#data = data;
    this.#position = 0;
  }
  readExactly(length) {
    if (this.#position + length > this.#data.length) {
      throw new ExactReadableEndedError();
    }
    const result = this.#data.subarray(this.#position, this.#position + length);
    this.#position += length;
    return result;
  }
};

// node_modules/@yume-chan/struct/esm/struct.js
var StructDeserializeError = class extends Error {
  constructor(message) {
    super(message);
  }
};
var StructNotEnoughDataError = class extends StructDeserializeError {
  constructor() {
    super("The underlying readable was ended before the struct was fully deserialized");
  }
};
var StructEmptyError = class extends StructDeserializeError {
  constructor() {
    super("The underlying readable doesn't contain any more struct");
  }
};
// @__NO_SIDE_EFFECTS__
function struct(fields, options) {
  const fieldList = Object.entries(fields);
  let size = 0;
  let byob = true;
  for (const [, field2] of fieldList) {
    size += field2.size;
    if (byob && field2.type !== "byob") {
      byob = false;
    }
  }
  const littleEndian = options.littleEndian;
  const extra = options.extra ? Object.getOwnPropertyDescriptors(options.extra) : void 0;
  return {
    littleEndian,
    fields,
    extra: options.extra,
    type: byob ? "byob" : "default",
    size,
    serialize(source, bufferOrContext) {
      const temp = { ...source };
      for (const [key, field2] of fieldList) {
        if (key in temp && "init" in field2) {
          const result = field2.init?.(temp[key], temp);
          temp[key] = result;
        }
      }
      const sizes = new Array(fieldList.length);
      const buffers = new Array(fieldList.length);
      {
        const context2 = { littleEndian };
        for (const [index2, [key, field2]] of fieldList.entries()) {
          if (field2.type === "byob") {
            sizes[index2] = field2.size;
          } else {
            buffers[index2] = field2.serialize(temp[key], context2);
            sizes[index2] = buffers[index2].length;
          }
        }
      }
      const size2 = sizes.reduce((sum, size3) => sum + size3, 0);
      let externalBuffer;
      let buffer2;
      let index;
      if (bufferOrContext instanceof Uint8Array) {
        if (bufferOrContext.length < size2) {
          throw new Error("Buffer too small");
        }
        externalBuffer = true;
        buffer2 = bufferOrContext;
        index = 0;
      } else if (typeof bufferOrContext === "object" && "buffer" in bufferOrContext) {
        externalBuffer = true;
        buffer2 = bufferOrContext.buffer;
        index = bufferOrContext.index ?? 0;
        if (buffer2.length - index < size2) {
          throw new Error("Buffer too small");
        }
      } else {
        externalBuffer = false;
        buffer2 = new Uint8Array(size2);
        index = 0;
      }
      const context = {
        buffer: buffer2,
        index,
        littleEndian
      };
      for (const [index2, [key, field2]] of fieldList.entries()) {
        if (buffers[index2]) {
          buffer2.set(buffers[index2], context.index);
        } else {
          field2.serialize(temp[key], context);
        }
        context.index += sizes[index2];
      }
      if (externalBuffer) {
        return size2;
      } else {
        return buffer2;
      }
    },
    deserialize: bipedal(function* (then, reader) {
      const startPosition = reader.position;
      const result = {};
      const context = {
        dependencies: result,
        littleEndian
      };
      try {
        for (const [key, field2] of fieldList) {
          result[key] = yield* then(field2.deserialize(reader, context));
        }
      } catch (e) {
        if (!(e instanceof ExactReadableEndedError)) {
          throw e;
        }
        if (reader.position === startPosition) {
          throw new StructEmptyError();
        } else {
          throw new StructNotEnoughDataError();
        }
      }
      if (extra) {
        Object.defineProperties(result, extra);
      }
      if (options.postDeserialize) {
        return options.postDeserialize.call(result, result);
      } else {
        return result;
      }
    })
  };
}

// node_modules/@yume-chan/struct/esm/extend.js
// @__NO_SIDE_EFFECTS__
function extend(base, fields, options) {
  return struct(Object.assign({}, base.fields, fields), {
    littleEndian: options?.littleEndian ?? base.littleEndian,
    extra: base.extra,
    postDeserialize: options?.postDeserialize
  });
}

// node_modules/@yume-chan/no-data-view/esm/int32.js
// @__NO_SIDE_EFFECTS__
function getInt32(buffer2, offset, littleEndian) {
  return littleEndian ? buffer2[offset] | buffer2[offset + 1] << 8 | buffer2[offset + 2] << 16 | buffer2[offset + 3] << 24 : buffer2[offset] << 24 | buffer2[offset + 1] << 16 | buffer2[offset + 2] << 8 | buffer2[offset + 3];
}
function setInt32(buffer2, offset, value, littleEndian) {
  if (littleEndian) {
    buffer2[offset] = value;
    buffer2[offset + 1] = value >> 8;
    buffer2[offset + 2] = value >> 16;
    buffer2[offset + 3] = value >> 24;
  } else {
    buffer2[offset] = value >> 24;
    buffer2[offset + 1] = value >> 16;
    buffer2[offset + 2] = value >> 8;
    buffer2[offset + 3] = value;
  }
}

// node_modules/@yume-chan/no-data-view/esm/int64.js
function setInt64LittleEndian(buffer2, offset, value) {
  buffer2[offset] = Number(value & 0xffn);
  buffer2[offset + 1] = Number(value >> 8n & 0xffn);
  buffer2[offset + 2] = Number(value >> 16n & 0xffn);
  buffer2[offset + 3] = Number(value >> 24n & 0xffn);
  buffer2[offset + 4] = Number(value >> 32n & 0xffn);
  buffer2[offset + 5] = Number(value >> 40n & 0xffn);
  buffer2[offset + 6] = Number(value >> 48n & 0xffn);
  buffer2[offset + 7] = Number(value >> 56n & 0xffn);
}
function setInt64BigEndian(buffer2, offset, value) {
  buffer2[offset] = Number(value >> 56n & 0xffn);
  buffer2[offset + 1] = Number(value >> 48n & 0xffn);
  buffer2[offset + 2] = Number(value >> 40n & 0xffn);
  buffer2[offset + 3] = Number(value >> 32n & 0xffn);
  buffer2[offset + 4] = Number(value >> 24n & 0xffn);
  buffer2[offset + 5] = Number(value >> 16n & 0xffn);
  buffer2[offset + 6] = Number(value >> 8n & 0xffn);
  buffer2[offset + 7] = Number(value & 0xffn);
}

// node_modules/@yume-chan/no-data-view/esm/uint32.js
// @__NO_SIDE_EFFECTS__
function getUint32LittleEndian(buffer2, offset) {
  return (buffer2[offset] | buffer2[offset + 1] << 8 | buffer2[offset + 2] << 16 | buffer2[offset + 3] << 24) >>> 0;
}
// @__NO_SIDE_EFFECTS__
function getUint32(buffer2, offset, littleEndian) {
  return littleEndian ? (buffer2[offset] | buffer2[offset + 1] << 8 | buffer2[offset + 2] << 16 | buffer2[offset + 3] << 24) >>> 0 : (buffer2[offset] << 24 | buffer2[offset + 1] << 16 | buffer2[offset + 2] << 8 | buffer2[offset + 3]) >>> 0;
}
function setUint32LittleEndian(buffer2, offset, value) {
  buffer2[offset] = value;
  buffer2[offset + 1] = value >> 8;
  buffer2[offset + 2] = value >> 16;
  buffer2[offset + 3] = value >> 24;
}
function setUint32(buffer2, offset, value, littleEndian) {
  if (littleEndian) {
    buffer2[offset] = value;
    buffer2[offset + 1] = value >> 8;
    buffer2[offset + 2] = value >> 16;
    buffer2[offset + 3] = value >> 24;
  } else {
    buffer2[offset] = value >> 24;
    buffer2[offset + 1] = value >> 16;
    buffer2[offset + 2] = value >> 8;
    buffer2[offset + 3] = value;
  }
}

// node_modules/@yume-chan/no-data-view/esm/uint64.js
function getUint64BigEndian(buffer2, offset) {
  return BigInt(buffer2[offset]) << 56n | BigInt(buffer2[offset + 1]) << 48n | BigInt(buffer2[offset + 2]) << 40n | BigInt(buffer2[offset + 3]) << 32n | BigInt(buffer2[offset + 4]) << 24n | BigInt(buffer2[offset + 5]) << 16n | BigInt(buffer2[offset + 6]) << 8n | BigInt(buffer2[offset + 7]);
}
function getUint64(buffer2, offset, littleEndian) {
  return littleEndian ? BigInt(buffer2[offset]) | BigInt(buffer2[offset + 1]) << 8n | BigInt(buffer2[offset + 2]) << 16n | BigInt(buffer2[offset + 3]) << 24n | BigInt(buffer2[offset + 4]) << 32n | BigInt(buffer2[offset + 5]) << 40n | BigInt(buffer2[offset + 6]) << 48n | BigInt(buffer2[offset + 7]) << 56n : BigInt(buffer2[offset]) << 56n | BigInt(buffer2[offset + 1]) << 48n | BigInt(buffer2[offset + 2]) << 40n | BigInt(buffer2[offset + 3]) << 32n | BigInt(buffer2[offset + 4]) << 24n | BigInt(buffer2[offset + 5]) << 16n | BigInt(buffer2[offset + 6]) << 8n | BigInt(buffer2[offset + 7]);
}
function setUint64(buffer2, offset, value, littleEndian) {
  if (littleEndian) {
    buffer2[offset] = Number(value & 0xffn);
    buffer2[offset + 1] = Number(value >> 8n & 0xffn);
    buffer2[offset + 2] = Number(value >> 16n & 0xffn);
    buffer2[offset + 3] = Number(value >> 24n & 0xffn);
    buffer2[offset + 4] = Number(value >> 32n & 0xffn);
    buffer2[offset + 5] = Number(value >> 40n & 0xffn);
    buffer2[offset + 6] = Number(value >> 48n & 0xffn);
    buffer2[offset + 7] = Number(value >> 56n & 0xffn);
  } else {
    buffer2[offset] = Number(value >> 56n & 0xffn);
    buffer2[offset + 1] = Number(value >> 48n & 0xffn);
    buffer2[offset + 2] = Number(value >> 40n & 0xffn);
    buffer2[offset + 3] = Number(value >> 32n & 0xffn);
    buffer2[offset + 4] = Number(value >> 24n & 0xffn);
    buffer2[offset + 5] = Number(value >> 16n & 0xffn);
    buffer2[offset + 6] = Number(value >> 8n & 0xffn);
    buffer2[offset + 7] = Number(value & 0xffn);
  }
}

// node_modules/@yume-chan/struct/esm/number.js
// @__NO_SIDE_EFFECTS__
function number(size, serialize, deserialize) {
  const fn = (() => fn);
  Object.assign(fn, field(size, "byob", serialize, deserialize));
  return fn;
}
var u8 = /* @__PURE__ */ number(1, (value, { buffer: buffer2, index }) => {
  buffer2[index] = value;
}, function* (then, reader) {
  const data = yield* then(reader.readExactly(1));
  return data[0];
});
var u32 = /* @__PURE__ */ number(4, (value, { buffer: buffer2, index, littleEndian }) => {
  setUint32(buffer2, index, value, littleEndian);
}, function* (then, reader, { littleEndian }) {
  const data = yield* then(reader.readExactly(4));
  return getUint32(data, 0, littleEndian);
});
var s32 = /* @__PURE__ */ number(4, (value, { buffer: buffer2, index, littleEndian }) => {
  setInt32(buffer2, index, value, littleEndian);
}, function* (then, reader, { littleEndian }) {
  const data = yield* then(reader.readExactly(4));
  return getInt32(data, 0, littleEndian);
});
var u64 = /* @__PURE__ */ number(8, (value, { buffer: buffer2, index, littleEndian }) => {
  setUint64(buffer2, index, value, littleEndian);
}, function* (then, reader, { littleEndian }) {
  const data = yield* then(reader.readExactly(8));
  return getUint64(data, 0, littleEndian);
});

// node_modules/@yume-chan/struct/esm/utils.js
var { TextEncoder: TextEncoder2, TextDecoder: TextDecoder2 } = globalThis;
var SharedEncoder = /* @__PURE__ */ new TextEncoder2();
var SharedDecoder = /* @__PURE__ */ new TextDecoder2();
// @__NO_SIDE_EFFECTS__
function encodeUtf8(input) {
  return SharedEncoder.encode(input);
}
// @__NO_SIDE_EFFECTS__
function decodeUtf8(buffer2) {
  return SharedDecoder.decode(buffer2);
}

// node_modules/@yume-chan/struct/esm/string.js
var string = (/* @__NO_SIDE_EFFECTS__ */ (lengthOrField) => {
  const field2 = buffer(lengthOrField, {
    convert: decodeUtf8,
    back: encodeUtf8
  });
  field2.as = () => field2;
  return field2;
});

// node_modules/@yume-chan/stream-extra/esm/stream.js
var { AbortController } = globalThis;
var ReadableStream = /* @__PURE__ */ (() => {
  const { ReadableStream: ReadableStream2 } = globalThis;
  if (!ReadableStream2.from) {
    ReadableStream2.from = function(iterable) {
      const iterator = Symbol.asyncIterator in iterable ? iterable[Symbol.asyncIterator]() : iterable[Symbol.iterator]();
      return new ReadableStream2({
        async pull(controller) {
          const result = await iterator.next();
          if (result.done) {
            controller.close();
            return;
          }
          controller.enqueue(result.value);
        },
        async cancel(reason) {
          await iterator.return?.(reason);
        }
      });
    };
  }
  if (!ReadableStream2.prototype[Symbol.asyncIterator] || !ReadableStream2.prototype.values) {
    ReadableStream2.prototype.values = async function* (options) {
      const reader = this.getReader();
      try {
        while (true) {
          const { done, value } = await reader.read();
          if (done) {
            return;
          }
          yield value;
        }
      } finally {
        if (!options?.preventCancel) {
          await reader.cancel();
        }
        reader.releaseLock();
      }
    };
    ReadableStream2.prototype[Symbol.asyncIterator] = // eslint-disable-next-line @typescript-eslint/unbound-method
    ReadableStream2.prototype.values;
  }
  return ReadableStream2;
})();
var { WritableStream, TransformStream } = globalThis;

// node_modules/@yume-chan/stream-extra/esm/task-queue.js
var TaskQueue = class {
  #ready;
  #disposed = false;
  enqueue(task, bail = false) {
    if (this.#disposed) {
      throw new Error("TaskQueue is disposed");
    }
    if (!this.#ready) {
      try {
        const result2 = task();
        if (isPromiseLike(result2)) {
          this.#ready = result2.then(() => {
          }, (e) => {
            if (bail) {
              throw e;
            }
          });
        }
        return result2;
      } catch (e) {
        if (bail) {
          const promise = Promise.reject(e);
          void promise.catch(() => {
          });
          this.#ready = promise;
        }
        throw e;
      }
    }
    const result = this.#ready.then(() => {
      if (this.#disposed) {
        throw new Error("TaskQueue is disposed");
      }
      return task();
    });
    this.#ready = result.then(() => {
    }, (e) => {
      if (bail || this.#disposed) {
        throw e;
      }
    });
    return result;
  }
  dispose() {
    this.#disposed = true;
  }
};

// node_modules/@yume-chan/stream-extra/esm/push-readable.js
var PushReadableStream = class extends ReadableStream {
  /**
   * Create a new `PushReadableStream` from a source.
   *
   * @param source If `source` returns a `Promise`, the stream will be closed
   * when the `Promise` is resolved, and be errored when the `Promise` is rejected.
   * @param strategy
   */
  constructor(source, strategy, logger) {
    let controller;
    const tasks = new TaskQueue();
    let zeroHighWaterMarkAllowEnqueue = false;
    let waterMarkLow;
    const abortController = new AbortController();
    let stopped = false;
    const enqueue = (chunk) => {
      logger?.({
        source: "producer",
        operation: "enqueue",
        value: chunk,
        phase: "start"
      });
      if (abortController.signal.aborted) {
        logger?.({
          source: "producer",
          operation: "enqueue",
          value: chunk,
          phase: "ignored"
        });
        return false;
      }
      if (controller.desiredSize === null) {
        controller.enqueue(chunk);
        throw new Error("unreachable");
      }
      if (zeroHighWaterMarkAllowEnqueue) {
        zeroHighWaterMarkAllowEnqueue = false;
        controller.enqueue(chunk);
        logger?.({
          source: "producer",
          operation: "enqueue",
          value: chunk,
          phase: "complete"
        });
        return true;
      }
      if (controller.desiredSize <= 0) {
        logger?.({
          source: "producer",
          operation: "enqueue",
          value: chunk,
          phase: "waiting"
        });
        waterMarkLow = new PromiseResolver();
        return waterMarkLow.promise.then(() => {
          controller.enqueue(chunk);
          logger?.({
            source: "producer",
            operation: "enqueue",
            value: chunk,
            phase: "complete"
          });
          return true;
        }, () => {
          logger?.({
            source: "producer",
            operation: "enqueue",
            value: chunk,
            phase: "ignored"
          });
          return false;
        });
      }
      controller.enqueue(chunk);
      logger?.({
        source: "producer",
        operation: "enqueue",
        value: chunk,
        phase: "complete"
      });
      return true;
    };
    const close = (explicit) => {
      logger?.({
        source: "producer",
        operation: "close",
        explicit,
        phase: "start"
      });
      if (abortController.signal.aborted || stopped && !explicit) {
        logger?.({
          source: "producer",
          operation: "close",
          explicit,
          phase: "ignored"
        });
        return;
      }
      controller.close();
      stopped = true;
      waterMarkLow?.reject();
      logger?.({
        source: "producer",
        operation: "close",
        explicit,
        phase: "complete"
      });
    };
    const error = (error2, explicit) => {
      logger?.({
        source: "producer",
        operation: "error",
        explicit,
        phase: "start"
      });
      stopped = true;
      controller.error(error2);
      waterMarkLow?.reject();
      logger?.({
        source: "producer",
        operation: "error",
        explicit,
        phase: "complete"
      });
    };
    super({
      start: (controller_) => {
        controller = controller_;
        const result = source({
          abortSignal: abortController.signal,
          enqueue: async (chunk) => (
            // Run `enqueue`s in serial
            // Use `async/await` to always return a `Promise`
            await tasks.enqueue(() => enqueue(chunk))
          ),
          close() {
            close(true);
          },
          error(e) {
            error(e, true);
          }
        });
        if (!stopped && isPromiseLike(result)) {
          result.then(() => close(false), (e) => error(e, false));
        }
      },
      pull: () => {
        logger?.({
          source: "consumer",
          operation: "pull",
          phase: "start"
        });
        if (waterMarkLow) {
          waterMarkLow.resolve(void 0);
          waterMarkLow = void 0;
        } else if (strategy?.highWaterMark === 0) {
          zeroHighWaterMarkAllowEnqueue = true;
        }
        logger?.({
          source: "consumer",
          operation: "pull",
          phase: "complete"
        });
      },
      cancel: (reason) => {
        logger?.({
          source: "consumer",
          operation: "cancel",
          phase: "start"
        });
        stopped = true;
        abortController.abort(reason);
        waterMarkLow?.reject();
        logger?.({
          source: "consumer",
          operation: "cancel",
          phase: "complete"
        });
      }
    }, strategy);
  }
};

// node_modules/@yume-chan/stream-extra/esm/try-close.js
function tryClose(value) {
  try {
    const result = value.close();
    if (isPromiseLike(result)) {
      return result.then(() => true, () => false);
    }
    return true;
  } catch {
    return false;
  }
}
async function tryCancel(stream) {
  try {
    await stream.cancel();
    return true;
  } catch {
    return false;
  }
}

// node_modules/@yume-chan/stream-extra/esm/buffered.js
var BufferedReadableStream = class {
  #buffered;
  // PERF: `subarray` is slow
  // don't use it until absolutely necessary
  #bufferedOffset = 0;
  #bufferedLength = 0;
  #position = 0;
  get position() {
    return this.#position;
  }
  stream;
  reader;
  constructor(stream) {
    this.stream = stream;
    this.reader = stream.getReader();
  }
  #readBuffered(length) {
    if (!this.#buffered) {
      return void 0;
    }
    const value = this.#buffered.subarray(this.#bufferedOffset, this.#bufferedOffset + length);
    if (this.#bufferedLength > length) {
      this.#position += length;
      this.#bufferedOffset += length;
      this.#bufferedLength -= length;
      return value;
    }
    this.#position += this.#bufferedLength;
    this.#buffered = void 0;
    this.#bufferedOffset = 0;
    this.#bufferedLength = 0;
    return value;
  }
  async #readSource(length) {
    const { done, value } = await this.reader.read();
    if (done) {
      throw new ExactReadableEndedError();
    }
    if (value.length > length) {
      this.#buffered = value;
      this.#bufferedOffset = length;
      this.#bufferedLength = value.length - length;
      this.#position += length;
      return value.subarray(0, length);
    }
    this.#position += value.length;
    return value;
  }
  iterateExactly(length) {
    let state = this.#buffered ? 0 : 1;
    return {
      next: () => {
        switch (state) {
          case 0: {
            const value = this.#readBuffered(length);
            if (value.length === length) {
              state = 2;
            } else {
              length -= value.length;
              state = 1;
            }
            return { done: false, value };
          }
          case 1:
            state = 3;
            return {
              done: false,
              value: this.#readSource(length).then((value) => {
                if (value.length === length) {
                  state = 2;
                } else {
                  length -= value.length;
                  state = 1;
                }
                return value;
              })
            };
          case 2:
            return { done: true, value: void 0 };
          case 3:
            throw new Error("Can't call `next` before previous Promise resolves");
          default:
            throw new Error("unreachable");
        }
      }
    };
  }
  readExactly = bipedal(function* (then, length) {
    let result;
    let index = 0;
    const initial = this.#readBuffered(length);
    if (initial) {
      if (initial.length === length) {
        return initial;
      }
      result = new Uint8Array(length);
      result.set(initial, index);
      index += initial.length;
      length -= initial.length;
    } else {
      result = new Uint8Array(length);
    }
    while (length > 0) {
      const value = yield* then(this.#readSource(length));
      result.set(value, index);
      index += value.length;
      length -= value.length;
    }
    return result;
  });
  /**
   * Return a readable stream with unconsumed data (if any) and
   * all data from the wrapped stream.
   * @returns A `ReadableStream`
   */
  release() {
    if (this.#bufferedLength > 0) {
      return new PushReadableStream(async (controller) => {
        const buffered = this.#buffered.subarray(this.#bufferedOffset);
        await controller.enqueue(buffered);
        controller.abortSignal.addEventListener("abort", () => {
          void tryCancel(this.reader);
        });
        while (true) {
          const { done, value } = await this.reader.read();
          if (done) {
            return;
          }
          await controller.enqueue(value);
        }
      });
    } else {
      this.reader.releaseLock();
      return this.stream;
    }
  }
  async cancel(reason) {
    await this.reader.cancel(reason);
  }
};

// node_modules/@yume-chan/stream-extra/esm/buffered-transform.js
var BufferedTransformStream = class {
  #readable;
  get readable() {
    return this.#readable;
  }
  #writable;
  get writable() {
    return this.#writable;
  }
  constructor(transform) {
    let bufferedStreamController;
    let writableStreamController;
    const buffered = new BufferedReadableStream(new PushReadableStream((controller) => {
      bufferedStreamController = controller;
    }));
    this.#readable = new ReadableStream({
      async pull(controller) {
        try {
          const value = await transform(buffered);
          controller.enqueue(value);
        } catch (e) {
          if (e instanceof StructEmptyError) {
            controller.close();
            return;
          }
          throw e;
        }
      },
      cancel: (reason) => {
        return writableStreamController.error(reason);
      }
    });
    this.#writable = new WritableStream({
      start(controller) {
        writableStreamController = controller;
      },
      async write(chunk) {
        await bufferedStreamController.enqueue(chunk);
      },
      abort() {
        bufferedStreamController.close();
      },
      close() {
        bufferedStreamController.close();
      }
    });
  }
};

// node_modules/@yume-chan/stream-extra/esm/concat.js
var ConcatStringStream = class {
  // PERF: rope (concat strings) is faster than `[].join('')`
  #result = "";
  #resolver = new PromiseResolver();
  #writable = new WritableStream({
    write: (chunk) => {
      this.#result += chunk;
    },
    close: () => {
      this.#resolver.resolve(this.#result);
      this.#readableController.enqueue(this.#result);
      this.#readableController.close();
    },
    abort: (reason) => {
      this.#resolver.reject(reason);
      this.#readableController.error(reason);
    }
  });
  get writable() {
    return this.#writable;
  }
  #readableController;
  #readable = new ReadableStream({
    start: (controller) => {
      this.#readableController = controller;
    }
  });
  get readable() {
    return this.#readable;
  }
  constructor() {
    void Object.defineProperties(this.#readable, {
      then: {
        get: () => this.#resolver.promise.then.bind(this.#resolver.promise)
      },
      catch: {
        get: () => this.#resolver.promise.catch.bind(this.#resolver.promise)
      },
      finally: {
        get: () => this.#resolver.promise.finally.bind(this.#resolver.promise)
      }
    });
  }
};
var ConcatBufferStream = class {
  #segments = [];
  #resolver = new PromiseResolver();
  #writable = new WritableStream({
    write: (chunk) => {
      this.#segments.push(chunk);
    },
    close: () => {
      let result;
      let offset = 0;
      switch (this.#segments.length) {
        case 0:
          result = EmptyUint8Array;
          break;
        case 1:
          result = this.#segments[0];
          break;
        default:
          result = new Uint8Array(this.#segments.reduce((prev, item) => prev + item.length, 0));
          for (const segment of this.#segments) {
            result.set(segment, offset);
            offset += segment.length;
          }
          break;
      }
      this.#resolver.resolve(result);
      this.#readableController.enqueue(result);
      this.#readableController.close();
    },
    abort: (reason) => {
      this.#resolver.reject(reason);
      this.#readableController.error(reason);
    }
  });
  get writable() {
    return this.#writable;
  }
  #readableController;
  #readable = new ReadableStream({
    start: (controller) => {
      this.#readableController = controller;
    }
  });
  get readable() {
    return this.#readable;
  }
  constructor() {
    void Object.defineProperties(this.#readable, {
      then: {
        get: () => this.#resolver.promise.then.bind(this.#resolver.promise)
      },
      catch: {
        get: () => this.#resolver.promise.catch.bind(this.#resolver.promise)
      },
      finally: {
        get: () => this.#resolver.promise.finally.bind(this.#resolver.promise)
      }
    });
  }
};

// node_modules/@yume-chan/stream-extra/esm/consumable/readable.js
var ConsumableReadableStream = class _ConsumableReadableStream extends ReadableStream {
  static async enqueue(controller, chunk) {
    const output = new Consumable(chunk);
    controller.enqueue(output);
    await output.consumed;
  }
  constructor(source, strategy) {
    let wrappedController;
    let wrappedStrategy;
    if (strategy) {
      wrappedStrategy = {};
      if ("highWaterMark" in strategy) {
        wrappedStrategy.highWaterMark = strategy.highWaterMark;
      }
      if ("size" in strategy) {
        wrappedStrategy.size = (chunk) => {
          return strategy.size(chunk.value);
        };
      }
    }
    super({
      start(controller) {
        wrappedController = {
          enqueue(chunk) {
            return _ConsumableReadableStream.enqueue(controller, chunk);
          },
          close() {
            controller.close();
          },
          error(reason) {
            controller.error(reason);
          }
        };
        return source.start?.(wrappedController);
      },
      pull() {
        return source.pull?.(wrappedController);
      },
      cancel(reason) {
        return source.cancel?.(reason);
      }
    }, wrappedStrategy);
  }
};

// node_modules/@yume-chan/stream-extra/esm/consumable/wrap-byte-readable.js
var ConsumableWrapByteReadableStream = class extends ReadableStream {
  constructor(stream, chunkSize, min) {
    const reader = stream.getReader({ mode: "byob" });
    let array = new Uint8Array(chunkSize);
    super({
      async pull(controller) {
        const { done, value } = await reader.read(array, { min });
        if (done) {
          controller.close();
          return;
        }
        await ConsumableReadableStream.enqueue(controller, value);
        array = new Uint8Array(value.buffer);
      },
      cancel(reason) {
        return reader.cancel(reason);
      }
    });
  }
};

// node_modules/@yume-chan/stream-extra/esm/consumable/wrap-writable.js
var ConsumableWrapWritableStream = class extends WritableStream {
  constructor(stream) {
    const writer = stream.getWriter();
    super({
      write(chunk) {
        return chunk.tryConsume((chunk2) => writer.write(chunk2));
      },
      abort(reason) {
        return writer.abort(reason);
      },
      close() {
        return writer.close();
      }
    });
  }
};

// node_modules/@yume-chan/stream-extra/esm/consumable/writable.js
var ConsumableWritableStream = class extends WritableStream {
  static async write(writer, value) {
    const consumable = new Consumable(value);
    await writer.write(consumable);
    await consumable.consumed;
  }
  constructor(sink, strategy) {
    let wrappedStrategy;
    if (strategy) {
      wrappedStrategy = {};
      if ("highWaterMark" in strategy) {
        wrappedStrategy.highWaterMark = strategy.highWaterMark;
      }
      if ("size" in strategy) {
        wrappedStrategy.size = (chunk) => {
          return strategy.size(chunk instanceof Consumable ? chunk.value : chunk);
        };
      }
    }
    super({
      start(controller) {
        return sink.start?.(controller);
      },
      write(chunk, controller) {
        return chunk.tryConsume((chunk2) => sink.write?.(chunk2, controller));
      },
      abort(reason) {
        return sink.abort?.(reason);
      },
      close() {
        return sink.close?.();
      }
    }, wrappedStrategy);
  }
};

// node_modules/@yume-chan/stream-extra/esm/task.js
var { console: console2 } = globalThis;
var createTask = /* @__PURE__ */ (() => console2?.createTask?.bind(console2) ?? (() => ({
  run(callback) {
    return callback();
  }
})))();

// node_modules/@yume-chan/stream-extra/esm/consumable.js
var Consumable = class {
  static WritableStream = ConsumableWritableStream;
  static WrapWritableStream = ConsumableWrapWritableStream;
  static ReadableStream = ConsumableReadableStream;
  static WrapByteReadableStream = ConsumableWrapByteReadableStream;
  #task;
  #resolver;
  value;
  consumed;
  constructor(value) {
    this.#task = createTask("Consumable");
    this.value = value;
    this.#resolver = new PromiseResolver();
    this.consumed = this.#resolver.promise;
  }
  consume() {
    this.#resolver.resolve();
  }
  error(error) {
    this.#resolver.reject(error);
  }
  tryConsume(callback) {
    try {
      let result = this.#task.run(() => callback(this.value));
      if (isPromiseLike(result)) {
        result = result.then((value) => {
          this.#resolver.resolve();
          return value;
        }, (e) => {
          this.#resolver.reject(e);
          throw e;
        });
      } else {
        this.#resolver.resolve();
      }
      return result;
    } catch (e) {
      this.#resolver.reject(e);
      throw e;
    }
  }
};

// node_modules/@yume-chan/stream-extra/esm/maybe-consumable/index.js
var maybe_consumable_exports = {};
__export(maybe_consumable_exports, {
  WrapWritableStream: () => MaybeConsumableWrapWritableStream,
  WritableStream: () => MaybeConsumableWritableStream,
  getValue: () => getValue,
  tryConsume: () => tryConsume
});

// node_modules/@yume-chan/stream-extra/esm/maybe-consumable/utils.js
function getValue(value) {
  return value instanceof Consumable ? value.value : value;
}
function tryConsume(value, callback) {
  if (value instanceof Consumable) {
    return value.tryConsume(callback);
  } else {
    return callback(value);
  }
}

// node_modules/@yume-chan/stream-extra/esm/maybe-consumable/wrap-writable.js
var MaybeConsumableWrapWritableStream = class extends WritableStream {
  constructor(stream) {
    const writer = stream.getWriter();
    super({
      write(chunk) {
        return tryConsume(chunk, (chunk2) => writer.write(chunk2));
      },
      abort(reason) {
        return writer.abort(reason);
      },
      close() {
        return writer.close();
      }
    });
  }
};

// node_modules/@yume-chan/stream-extra/esm/maybe-consumable/writable.js
var MaybeConsumableWritableStream = class extends WritableStream {
  constructor(sink, strategy) {
    let wrappedStrategy;
    if (strategy) {
      wrappedStrategy = {};
      if ("highWaterMark" in strategy) {
        wrappedStrategy.highWaterMark = strategy.highWaterMark;
      }
      if ("size" in strategy) {
        wrappedStrategy.size = (chunk) => {
          return strategy.size(chunk instanceof Consumable ? chunk.value : chunk);
        };
      }
    }
    super({
      start(controller) {
        return sink.start?.(controller);
      },
      write(chunk, controller) {
        return tryConsume(chunk, (chunk2) => sink.write?.(chunk2, controller));
      },
      abort(reason) {
        return sink.abort?.(reason);
      },
      close() {
        return sink.close?.();
      }
    }, wrappedStrategy);
  }
};

// node_modules/@yume-chan/stream-extra/esm/distribution.js
var BufferCombiner = class {
  #capacity;
  #buffer;
  #offset;
  #available;
  constructor(size) {
    this.#capacity = size;
    this.#buffer = new Uint8Array(size);
    this.#offset = 0;
    this.#available = size;
  }
  /**
   * Pushes data to the combiner.
   * @param data The input data to be split or combined.
   * @returns
   * A generator that yields buffers of specified size.
   * It may yield the same buffer multiple times, consume the data before calling `next`.
   */
  *push(data) {
    let offset = 0;
    let available = data.length;
    if (this.#offset !== 0) {
      if (available >= this.#available) {
        this.#buffer.set(data.subarray(0, this.#available), this.#offset);
        offset += this.#available;
        available -= this.#available;
        yield this.#buffer;
        this.#offset = 0;
        this.#available = this.#capacity;
        if (available === 0) {
          return;
        }
      } else {
        this.#buffer.set(data, this.#offset);
        this.#offset += available;
        this.#available -= available;
        return;
      }
    }
    while (available >= this.#capacity) {
      const end = offset + this.#capacity;
      yield data.subarray(offset, end);
      offset = end;
      available -= this.#capacity;
    }
    if (available > 0) {
      this.#buffer.set(data.subarray(offset), this.#offset);
      this.#offset += available;
      this.#available -= available;
    }
  }
  flush() {
    if (this.#offset === 0) {
      return void 0;
    }
    const output = this.#buffer.subarray(0, this.#offset);
    this.#offset = 0;
    this.#available = this.#capacity;
    return output;
  }
};
var DistributionStream = class extends TransformStream {
  constructor(size, combine = false) {
    const combiner = combine ? new BufferCombiner(size) : void 0;
    super({
      async transform(chunk, controller) {
        await maybe_consumable_exports.tryConsume(chunk, async (chunk2) => {
          if (combiner) {
            for (const buffer2 of combiner.push(chunk2)) {
              await Consumable.ReadableStream.enqueue(controller, buffer2);
            }
          } else {
            let offset = 0;
            let available = chunk2.length;
            while (available > 0) {
              const end = offset + size;
              await Consumable.ReadableStream.enqueue(controller, chunk2.subarray(offset, end));
              offset = end;
              available -= size;
            }
          }
        });
      },
      flush(controller) {
        if (combiner) {
          const data = combiner.flush();
          if (data) {
            controller.enqueue(data);
          }
        }
      }
    });
  }
};

// node_modules/@yume-chan/stream-extra/esm/wrap-readable.js
function getWrappedReadableStream(wrapper, controller) {
  if ("start" in wrapper) {
    return wrapper.start(controller);
  } else if (typeof wrapper === "function") {
    return wrapper(controller);
  } else {
    return wrapper;
  }
}
var WrapReadableStream = class extends ReadableStream {
  readable;
  #reader;
  constructor(wrapper, strategy) {
    super({
      start: async (controller) => {
        const readable = await getWrappedReadableStream(wrapper, controller);
        this.readable = readable;
        this.#reader = this.readable.getReader();
      },
      pull: async (controller) => {
        const { done, value } = await this.#reader.read().catch((e) => {
          if ("error" in wrapper) {
            wrapper.error(e);
          }
          throw e;
        });
        if (done) {
          controller.close();
          if ("close" in wrapper) {
            await wrapper.close?.();
          }
        } else {
          controller.enqueue(value);
        }
      },
      cancel: async (reason) => {
        await this.#reader.cancel(reason);
        if ("cancel" in wrapper) {
          await wrapper.cancel?.(reason);
        }
      }
    }, strategy);
  }
};

// node_modules/@yume-chan/stream-extra/esm/duplex.js
var NOOP = () => {
};
var DuplexStreamFactory = class {
  #readableControllers = [];
  #writers = [];
  #writableClosed = false;
  get writableClosed() {
    return this.#writableClosed;
  }
  #closed = new PromiseResolver();
  get closed() {
    return this.#closed.promise;
  }
  #options;
  constructor(options) {
    this.#options = options ?? {};
  }
  wrapReadable(readable, strategy) {
    return new WrapReadableStream({
      start: (controller) => {
        this.#readableControllers.push(controller);
        return readable;
      },
      cancel: async () => {
        await this.close();
      },
      close: async () => {
        await this.dispose();
      }
    }, strategy);
  }
  createWritable(stream) {
    const writer = stream.getWriter();
    this.#writers.push(writer);
    return new WritableStream({
      write: async (chunk) => {
        await writer.write(chunk);
      },
      abort: async (reason) => {
        await writer.abort(reason);
        await this.close();
      },
      close: async () => {
        await writer.close().catch(NOOP);
        await this.close();
      }
    });
  }
  async close() {
    if (this.#writableClosed) {
      return;
    }
    this.#writableClosed = true;
    if (await this.#options.close?.() !== false) {
      await this.dispose();
    }
    for (const writer of this.#writers) {
      writer.close().catch(NOOP);
    }
  }
  async dispose() {
    this.#writableClosed = true;
    this.#closed.resolve();
    for (const controller of this.#readableControllers) {
      tryClose(controller);
    }
    await this.#options.dispose?.();
  }
};

// node_modules/@yume-chan/stream-extra/esm/encoding.js
var Global = globalThis;
var TextDecoderStream = Global.TextDecoderStream;
var TextEncoderStream = Global.TextEncoderStream;

// node_modules/@yume-chan/stream-extra/esm/pipe-from.js
function pipeFrom(writable, pair) {
  const writer = pair.writable.getWriter();
  const pipe = pair.readable.pipeTo(writable);
  return new WritableStream({
    async write(chunk) {
      await writer.write(chunk);
    },
    async close() {
      await writer.close();
      await pipe;
    }
  });
}

// node_modules/@yume-chan/stream-extra/esm/struct-deserialize.js
var StructDeserializeStream = class extends BufferedTransformStream {
  constructor(struct2) {
    super((stream) => {
      return struct2.deserialize(stream);
    });
  }
};

// node_modules/@yume-chan/event/esm/disposable.js
var AutoDisposable = class {
  #disposables = [];
  constructor() {
    this.dispose = this.dispose.bind(this);
  }
  addDisposable(disposable) {
    this.#disposables.push(disposable);
    return disposable;
  }
  dispose() {
    for (const disposable of this.#disposables) {
      disposable.dispose();
    }
    this.#disposables = [];
  }
};

// node_modules/@yume-chan/event/esm/event-emitter.js
var EventEmitter = class {
  listeners = [];
  constructor() {
    this.event = this.event.bind(this);
  }
  addEventListener(info) {
    this.listeners.push(info);
    const remove = () => {
      const index = this.listeners.indexOf(info);
      if (index !== -1) {
        this.listeners.splice(index, 1);
      }
    };
    remove.dispose = remove;
    return remove;
  }
  event = (listener, thisArg, ...args) => {
    const info = {
      listener,
      thisArg,
      args
    };
    return this.addEventListener(info);
  };
  fire(e) {
    for (const info of this.listeners.slice()) {
      info.listener.call(info.thisArg, e, ...info.args);
    }
  }
  dispose() {
    this.listeners.length = 0;
  }
};

// node_modules/@yume-chan/event/esm/sticky-event-emitter.js
var Undefined = /* @__PURE__ */ Symbol("undefined");
var StickyEventEmitter = class extends EventEmitter {
  #value = Undefined;
  addEventListener(info) {
    if (this.#value !== Undefined) {
      info.listener.call(info.thisArg, this.#value, ...info.args);
    }
    return super.addEventListener(info);
  }
  fire(e) {
    this.#value = e;
    super.fire(e);
  }
};

// node_modules/@yume-chan/adb/esm/commands/base.js
var AdbServiceBase = class extends AutoDisposable {
  #adb;
  get adb() {
    return this.#adb;
  }
  constructor(adb) {
    super();
    this.#adb = adb;
  }
};

// node_modules/@yume-chan/adb/esm/commands/framebuffer.js
var Version = struct({ version: u32 }, { littleEndian: true });
var AdbFrameBufferV1 = struct({
  bpp: u32,
  size: u32,
  width: u32,
  height: u32,
  red_offset: u32,
  red_length: u32,
  blue_offset: u32,
  blue_length: u32,
  green_offset: u32,
  green_length: u32,
  alpha_offset: u32,
  alpha_length: u32,
  data: buffer("size")
}, { littleEndian: true });
var AdbFrameBufferV2 = struct({
  bpp: u32,
  colorSpace: u32,
  size: u32,
  width: u32,
  height: u32,
  red_offset: u32,
  red_length: u32,
  blue_offset: u32,
  blue_length: u32,
  green_offset: u32,
  green_length: u32,
  alpha_offset: u32,
  alpha_length: u32,
  data: buffer("size")
}, { littleEndian: true });
var AdbFrameBufferError = class extends Error {
  constructor(message, options) {
    super(message, options);
  }
};
var AdbFrameBufferUnsupportedVersionError = class extends AdbFrameBufferError {
  constructor(version) {
    super(`Unsupported FrameBuffer version ${version}`);
  }
};
var AdbFrameBufferForbiddenError = class extends AdbFrameBufferError {
  constructor() {
    super("FrameBuffer is disabled by current app");
  }
};
async function framebuffer(adb) {
  const socket = await adb.createSocket("framebuffer:");
  const stream = new BufferedReadableStream(socket.readable);
  let version;
  try {
    ({ version } = await Version.deserialize(stream));
  } catch (e) {
    if (e instanceof StructEmptyError) {
      throw new AdbFrameBufferForbiddenError();
    }
    throw e;
  }
  switch (version) {
    case 1:
      return await AdbFrameBufferV1.deserialize(stream);
    case 2:
      return await AdbFrameBufferV2.deserialize(stream);
    default:
      throw new AdbFrameBufferUnsupportedVersionError(version);
  }
}

// node_modules/@yume-chan/adb/esm/commands/power.js
var AdbPower = class extends AdbServiceBase {
  reboot(mode = "") {
    return this.adb.createSocketAndWait(`reboot:${mode}`);
  }
  bootloader() {
    return this.reboot("bootloader");
  }
  fastboot() {
    return this.reboot("fastboot");
  }
  recovery() {
    return this.reboot("recovery");
  }
  sideload() {
    return this.reboot("sideload");
  }
  /**
   * Reboot to Qualcomm Emergency Download (EDL) Mode.
   *
   * Only works on some Qualcomm devices.
   */
  qualcommEdlMode() {
    return this.reboot("edl");
  }
  powerOff() {
    return this.adb.subprocess.noneProtocol.spawnWaitText(["reboot", "-p"]);
  }
  powerButton(longPress = false) {
    const args = ["input", "keyevent"];
    if (longPress) {
      args.push("--longpress");
    }
    args.push("POWER");
    return this.adb.subprocess.noneProtocol.spawnWaitText(args);
  }
  /**
   * Reboot to Samsung Odin download mode.
   *
   * Only works on Samsung devices.
   */
  samsungOdin() {
    return this.reboot("download");
  }
};

// node_modules/@yume-chan/adb/esm/utils/array-buffer.js
function toLocalUint8Array(value) {
  if (value.buffer instanceof ArrayBuffer) {
    return value;
  }
  const copy = new Uint8Array(value.length);
  copy.set(value);
  return copy;
}

// node_modules/@yume-chan/adb/esm/utils/auto-reset-event.js
var AutoResetEvent = class {
  #set;
  #queue = [];
  constructor(initialSet = false) {
    this.#set = initialSet;
  }
  wait() {
    if (!this.#set) {
      this.#set = true;
      if (this.#queue.length === 0) {
        return Promise.resolve();
      }
    }
    const resolver = new PromiseResolver();
    this.#queue.push(resolver);
    return resolver.promise;
  }
  notifyOne() {
    if (this.#queue.length !== 0) {
      this.#queue.pop().resolve();
    } else {
      this.#set = false;
    }
  }
  dispose() {
    for (const item of this.#queue) {
      item.reject(new Error("The AutoResetEvent has been disposed"));
    }
    this.#queue.length = 0;
  }
};

// node_modules/@yume-chan/adb/esm/utils/base64.js
var [charToIndex, indexToChar, paddingChar] = /* @__PURE__ */ (() => {
  const charToIndex2 = [];
  const indexToChar2 = [];
  const paddingChar2 = "=".charCodeAt(0);
  function addRange(start, end) {
    const charCodeStart = start.charCodeAt(0);
    const charCodeEnd = end.charCodeAt(0);
    for (let charCode = charCodeStart; charCode <= charCodeEnd; charCode += 1) {
      charToIndex2[charCode] = indexToChar2.length;
      indexToChar2.push(charCode);
    }
  }
  addRange("A", "Z");
  addRange("a", "z");
  addRange("0", "9");
  addRange("+", "+");
  addRange("/", "/");
  return [charToIndex2, indexToChar2, paddingChar2];
})();
function calculateBase64EncodedLength(inputLength) {
  const remainder = inputLength % 3;
  const paddingLength = remainder !== 0 ? 3 - remainder : 0;
  return [(inputLength + paddingLength) / 3 * 4, paddingLength];
}
function encodeBase64(input, output) {
  const [outputLength, paddingLength] = calculateBase64EncodedLength(input.length);
  if (!output) {
    output = new Uint8Array(outputLength);
    encodeForward(input, output, paddingLength);
    return output;
  } else {
    if (output.length < outputLength) {
      throw new TypeError("output buffer is too small");
    }
    output = output.subarray(0, outputLength);
    if (input.buffer !== output.buffer) {
      encodeForward(input, output, paddingLength);
    } else if (output.byteOffset + output.length - (paddingLength + 1) <= input.byteOffset + input.length) {
      encodeForward(input, output, paddingLength);
    } else if (output.byteOffset >= input.byteOffset - 1) {
      encodeBackward(input, output, paddingLength);
    } else {
      throw new TypeError("input and output cannot overlap");
    }
    return outputLength;
  }
}
function encodeForward(input, output, paddingLength) {
  let inputIndex = 0;
  let outputIndex = 0;
  while (inputIndex < input.length - 2) {
    const x = input[inputIndex];
    inputIndex += 1;
    const y = input[inputIndex];
    inputIndex += 1;
    const z = input[inputIndex];
    inputIndex += 1;
    output[outputIndex] = indexToChar[x >> 2];
    outputIndex += 1;
    output[outputIndex] = indexToChar[(x & 3) << 4 | y >> 4];
    outputIndex += 1;
    output[outputIndex] = indexToChar[(y & 15) << 2 | z >> 6];
    outputIndex += 1;
    output[outputIndex] = indexToChar[z & 63];
    outputIndex += 1;
  }
  if (paddingLength === 2) {
    const x = input[inputIndex];
    output[outputIndex] = indexToChar[x >> 2];
    outputIndex += 1;
    output[outputIndex] = indexToChar[(x & 3) << 4];
    outputIndex += 1;
    output[outputIndex] = paddingChar;
    outputIndex += 1;
    output[outputIndex] = paddingChar;
  } else if (paddingLength === 1) {
    const x = input[inputIndex];
    inputIndex += 1;
    const y = input[inputIndex];
    output[outputIndex] = indexToChar[x >> 2];
    outputIndex += 1;
    output[outputIndex] = indexToChar[(x & 3) << 4 | y >> 4];
    outputIndex += 1;
    output[outputIndex] = indexToChar[(y & 15) << 2];
    outputIndex += 1;
    output[outputIndex] = paddingChar;
  }
}
function encodeBackward(input, output, paddingLength) {
  let inputIndex = input.length - 1;
  let outputIndex = output.length - 1;
  if (paddingLength === 2) {
    const x = input[inputIndex];
    inputIndex -= 1;
    output[outputIndex] = paddingChar;
    outputIndex -= 1;
    output[outputIndex] = paddingChar;
    outputIndex -= 1;
    output[outputIndex] = indexToChar[(x & 3) << 4];
    outputIndex -= 1;
    output[outputIndex] = indexToChar[x >> 2];
    outputIndex -= 1;
  } else if (paddingLength === 1) {
    const y = input[inputIndex];
    inputIndex -= 1;
    const x = input[inputIndex];
    inputIndex -= 1;
    output[outputIndex] = paddingChar;
    outputIndex -= 1;
    output[outputIndex] = indexToChar[(y & 15) << 2];
    outputIndex -= 1;
    output[outputIndex] = indexToChar[(x & 3) << 4 | y >> 4];
    outputIndex -= 1;
    output[outputIndex] = indexToChar[x >> 2];
    outputIndex -= 1;
  }
  while (inputIndex >= 0) {
    const z = input[inputIndex];
    inputIndex -= 1;
    const y = input[inputIndex];
    inputIndex -= 1;
    const x = input[inputIndex];
    inputIndex -= 1;
    output[outputIndex] = indexToChar[z & 63];
    outputIndex -= 1;
    output[outputIndex] = indexToChar[(y & 15) << 2 | z >> 6];
    outputIndex -= 1;
    output[outputIndex] = indexToChar[(x & 3) << 4 | y >> 4];
    outputIndex -= 1;
    output[outputIndex] = indexToChar[x >> 2];
    outputIndex -= 1;
  }
}

// node_modules/@yume-chan/adb/esm/utils/hex.js
function hexCharToNumber(char) {
  if (char < 48) {
    throw new TypeError(`Invalid hex char ${char}`);
  }
  if (char < 58) {
    return char - 48;
  }
  if (char < 65) {
    throw new TypeError(`Invalid hex char ${char}`);
  }
  if (char < 71) {
    return char - 55;
  }
  if (char < 97) {
    throw new TypeError(`Invalid hex char ${char}`);
  }
  if (char < 103) {
    return char - 87;
  }
  throw new TypeError(`Invalid hex char ${char}`);
}
function hexToNumber(data) {
  let result = 0;
  for (let i = 0; i < data.length; i += 1) {
    result = result << 4 | hexCharToNumber(data[i]);
  }
  return result;
}

// node_modules/@yume-chan/adb/esm/utils/no-op.js
var NOOP2 = /* @__NO_SIDE_EFFECTS__ */ () => {
};
function unreachable(...args) {
  throw new Error("Unreachable. Arguments:\n" + args.join("\n"));
}

// node_modules/@yume-chan/adb/esm/utils/sequence-equal.js
function sequenceEqual(a, b) {
  if (a.length !== b.length) {
    return false;
  }
  for (let i = 0; i < a.length; i += 1) {
    if (a[i] !== b[i]) {
      return false;
    }
  }
  return true;
}

// node_modules/@yume-chan/adb/esm/commands/reverse.js
var AdbReverseStringResponse = struct({
  length: string(4),
  content: string({
    field: "length",
    convert(value) {
      return Number.parseInt(value, 16);
    },
    back(value) {
      return value.toString(16).padStart(4, "0");
    }
  })
}, { littleEndian: true });
var AdbReverseError = class extends Error {
  constructor(message) {
    super(message);
  }
};
var AdbReverseNotSupportedError = class extends AdbReverseError {
  constructor() {
    super("ADB reverse tunnel is not supported on this device when connected wirelessly.");
  }
};
var AdbReverseErrorResponse = extend(AdbReverseStringResponse, {}, {
  postDeserialize(value) {
    if (value.content === "more than one device/emulator") {
      throw new AdbReverseNotSupportedError();
    } else {
      throw new AdbReverseError(value.content);
    }
  }
});
function decimalToNumber(buffer2) {
  let value = 0;
  for (const byte of buffer2) {
    if (byte < 48 || byte > 57) {
      return value;
    }
    value = value * 10 + byte - 48;
  }
  return value;
}
var OKAY = encodeUtf8("OKAY");
var AdbReverseService = class extends AdbServiceBase {
  #deviceAddressToLocalAddress = /* @__PURE__ */ new Map();
  async createBufferedStream(service) {
    const socket = await this.adb.createSocket(service);
    return new BufferedReadableStream(socket.readable);
  }
  async sendRequest(service) {
    const stream = await this.createBufferedStream(service);
    const response = await stream.readExactly(4);
    if (!sequenceEqual(response, OKAY)) {
      await AdbReverseErrorResponse.deserialize(stream);
    }
    return stream;
  }
  /**
   * Get a list of all reverse port forwarding on the device.
   */
  async list() {
    const stream = await this.createBufferedStream("reverse:list-forward");
    const response = await AdbReverseStringResponse.deserialize(stream);
    return response.content.split("\n").filter((line) => !!line).map((line) => {
      const [deviceSerial, localName, remoteName] = line.split(" ");
      return { deviceSerial, localName, remoteName };
    });
  }
  /**
   * Add a reverse port forwarding for a program that already listens on a port.
   */
  async addExternal(deviceAddress, localAddress) {
    const stream = await this.sendRequest(`reverse:forward:${deviceAddress};${localAddress}`);
    if (deviceAddress.startsWith("tcp:")) {
      const position = stream.position;
      try {
        const length = hexToNumber(await stream.readExactly(4));
        const port = decimalToNumber(await stream.readExactly(length));
        deviceAddress = `tcp:${port}`;
      } catch (e) {
        if (e instanceof ExactReadableEndedError && stream.position === position) {
        } else {
          throw e;
        }
      }
    }
    return deviceAddress;
  }
  /**
   * Add a reverse port forwarding.
   */
  async add(deviceAddress, handler, localAddress) {
    localAddress = await this.adb.transport.addReverseTunnel(handler, localAddress);
    try {
      deviceAddress = await this.addExternal(deviceAddress, localAddress);
      this.#deviceAddressToLocalAddress.set(deviceAddress, localAddress);
      return deviceAddress;
    } catch (e) {
      await this.adb.transport.removeReverseTunnel(localAddress);
      throw e;
    }
  }
  /**
   * Remove a reverse port forwarding.
   */
  async remove(deviceAddress) {
    const localAddress = this.#deviceAddressToLocalAddress.get(deviceAddress);
    if (localAddress) {
      await this.adb.transport.removeReverseTunnel(localAddress);
    }
    await this.sendRequest(`reverse:killforward:${deviceAddress}`);
  }
  /**
   * Remove all reverse port forwarding, including the ones added by other programs.
   */
  async removeAll() {
    await this.adb.transport.clearReverseTunnels();
    this.#deviceAddressToLocalAddress.clear();
    await this.sendRequest(`reverse:killforward-all`);
  }
};

// node_modules/@yume-chan/adb/esm/commands/subprocess/none/process.js
var AdbNoneProtocolProcessImpl = class {
  #socket;
  get stdin() {
    return this.#socket.writable;
  }
  get output() {
    return this.#socket.readable;
  }
  #exited;
  get exited() {
    return this.#exited;
  }
  constructor(socket, signal) {
    this.#socket = socket;
    if (signal) {
      const exited = new PromiseResolver();
      this.#socket.closed.then(() => exited.resolve(void 0), (e) => exited.reject(e));
      signal.addEventListener("abort", () => {
        exited.reject(signal.reason);
        this.#socket.close();
      });
      this.#exited = exited.promise;
    } else {
      this.#exited = this.#socket.closed;
    }
  }
  kill() {
    return this.#socket.close();
  }
};

// node_modules/@yume-chan/adb/esm/commands/subprocess/none/pty.js
var AdbNoneProtocolPtyProcess = class {
  #socket;
  #writer;
  #input;
  get input() {
    return this.#input;
  }
  get output() {
    return this.#socket.readable;
  }
  get exited() {
    return this.#socket.closed;
  }
  constructor(socket) {
    this.#socket = socket;
    this.#writer = this.#socket.writable.getWriter();
    this.#input = new maybe_consumable_exports.WritableStream({
      write: (chunk) => this.#writer.write(chunk)
    });
  }
  sigint() {
    return this.#writer.write(new Uint8Array([3]));
  }
  kill() {
    return this.#socket.close();
  }
};

// node_modules/@yume-chan/adb/esm/commands/subprocess/utils.js
function escapeArg(s) {
  let result = "";
  result += `'`;
  let base = 0;
  while (true) {
    const found = s.indexOf(`'`, base);
    if (found === -1) {
      result += s.substring(base);
      break;
    }
    result += s.substring(base, found);
    result += String.raw`'\''`;
    base = found + 1;
  }
  result += `'`;
  return result;
}
function splitCommand(command) {
  const result = [];
  let quote;
  let isEscaped = false;
  let start = 0;
  for (let i = 0, len = command.length; i < len; i += 1) {
    if (isEscaped) {
      isEscaped = false;
      continue;
    }
    const char = command.charAt(i);
    switch (char) {
      case " ":
        if (!quote && i !== start) {
          result.push(command.substring(start, i));
          start = i + 1;
        }
        break;
      case "'":
      case '"':
        if (!quote) {
          quote = char;
        } else if (char === quote) {
          quote = void 0;
        }
        break;
      case "\\":
        isEscaped = true;
        break;
    }
  }
  if (start < command.length) {
    result.push(command.substring(start));
  }
  return result;
}

// node_modules/@yume-chan/adb/esm/commands/subprocess/none/spawner.js
var AdbNoneProtocolSpawner = class {
  #spawn;
  constructor(spawn) {
    this.#spawn = spawn;
  }
  spawn(command, signal) {
    signal?.throwIfAborted();
    if (typeof command === "string") {
      command = splitCommand(command);
    }
    return this.#spawn(command, signal);
  }
  async spawnWait(command) {
    const process = await this.spawn(command);
    return await process.output.pipeThrough(new ConcatBufferStream());
  }
  async spawnWaitText(command) {
    const process = await this.spawn(command);
    return await process.output.pipeThrough(new TextDecoderStream()).pipeThrough(new ConcatStringStream());
  }
};

// node_modules/@yume-chan/adb/esm/commands/subprocess/none/service.js
var AdbNoneProtocolSubprocessService = class extends AdbNoneProtocolSpawner {
  #adb;
  get adb() {
    return this.#adb;
  }
  constructor(adb) {
    super(async (command, signal) => {
      const socket = await this.#adb.createSocket(`exec:${command.join(" ")}`);
      if (signal?.aborted) {
        await socket.close();
        throw signal.reason;
      }
      return new AdbNoneProtocolProcessImpl(socket, signal);
    });
    this.#adb = adb;
  }
  async pty(command) {
    if (command === void 0) {
      command = "";
    } else if (Array.isArray(command)) {
      command = command.join(" ");
    }
    return new AdbNoneProtocolPtyProcess(
      // https://github.com/microsoft/typescript/issues/17002
      await this.#adb.createSocket(`shell:${command}`)
    );
  }
};

// node_modules/@yume-chan/adb/esm/features.js
var AdbFeature = {
  ShellV2: "shell_v2",
  Cmd: "cmd",
  StatV2: "stat_v2",
  ListV2: "ls_v2",
  FixedPushMkdir: "fixed_push_mkdir",
  Abb: "abb",
  AbbExec: "abb_exec",
  SendReceiveV2: "sendrecv_v2",
  DelayedAck: "delayed_ack"
};

// node_modules/@yume-chan/adb/esm/commands/subprocess/shell/shared.js
var AdbShellProtocolId = {
  Stdin: 0,
  Stdout: 1,
  Stderr: 2,
  Exit: 3,
  CloseStdin: 4,
  WindowSizeChange: 5
};
var AdbShellProtocolPacket = struct({
  id: u8(),
  data: buffer(u32)
}, { littleEndian: true });

// node_modules/@yume-chan/adb/esm/commands/subprocess/shell/process.js
var AdbShellProtocolProcessImpl = class {
  #socket;
  #writer;
  #stdin;
  get stdin() {
    return this.#stdin;
  }
  #stdout;
  get stdout() {
    return this.#stdout;
  }
  #stderr;
  get stderr() {
    return this.#stderr;
  }
  #exited;
  get exited() {
    return this.#exited;
  }
  constructor(socket, signal) {
    this.#socket = socket;
    let stdoutController;
    let stderrController;
    this.#stdout = new PushReadableStream((controller) => {
      stdoutController = controller;
    });
    this.#stderr = new PushReadableStream((controller) => {
      stderrController = controller;
    });
    const exited = new PromiseResolver();
    this.#exited = exited.promise;
    socket.readable.pipeThrough(new StructDeserializeStream(AdbShellProtocolPacket)).pipeTo(new WritableStream({
      write: async (chunk) => {
        switch (chunk.id) {
          case AdbShellProtocolId.Exit:
            exited.resolve(chunk.data[0]);
            break;
          case AdbShellProtocolId.Stdout:
            await stdoutController.enqueue(chunk.data);
            break;
          case AdbShellProtocolId.Stderr:
            await stderrController.enqueue(chunk.data);
            break;
          default:
            break;
        }
      }
    })).then(() => {
      stdoutController.close();
      stderrController.close();
      exited.reject(new Error("Socket ended without exit message"));
    }, (e) => {
      stdoutController.error(e);
      stderrController.error(e);
      exited.reject(e);
    });
    if (signal) {
      signal.addEventListener("abort", () => {
        exited.reject(signal.reason);
        this.#socket.close();
      });
    }
    this.#writer = this.#socket.writable.getWriter();
    this.#stdin = new maybe_consumable_exports.WritableStream({
      write: async (chunk) => {
        await this.#writer.write(AdbShellProtocolPacket.serialize({
          id: AdbShellProtocolId.Stdin,
          data: chunk
        }));
      },
      close: () => (
        // Only shell protocol + raw mode supports closing stdin
        this.#writer.write(AdbShellProtocolPacket.serialize({
          id: AdbShellProtocolId.CloseStdin,
          data: EmptyUint8Array
        }))
      )
    });
  }
  kill() {
    return this.#socket.close();
  }
};

// node_modules/@yume-chan/adb/esm/commands/subprocess/shell/pty.js
var AdbShellProtocolPtyProcess = class {
  #socket;
  #writer;
  #input;
  get input() {
    return this.#input;
  }
  #stdout;
  get output() {
    return this.#stdout;
  }
  #exited = new PromiseResolver();
  get exited() {
    return this.#exited.promise;
  }
  constructor(socket) {
    this.#socket = socket;
    let stdoutController;
    this.#stdout = new PushReadableStream((controller) => {
      stdoutController = controller;
    });
    socket.readable.pipeThrough(new StructDeserializeStream(AdbShellProtocolPacket)).pipeTo(new WritableStream({
      write: async (chunk) => {
        switch (chunk.id) {
          case AdbShellProtocolId.Exit:
            this.#exited.resolve(chunk.data[0]);
            break;
          case AdbShellProtocolId.Stdout:
            await stdoutController.enqueue(chunk.data);
            break;
        }
      }
    })).then(() => {
      stdoutController.close();
      this.#exited.reject(new Error("Socket ended without exit message"));
    }, (e) => {
      stdoutController.error(e);
      this.#exited.reject(e);
    });
    this.#writer = this.#socket.writable.getWriter();
    this.#input = new maybe_consumable_exports.WritableStream({
      write: (chunk) => this.#writeStdin(chunk)
    });
  }
  #writeStdin(chunk) {
    return this.#writer.write(AdbShellProtocolPacket.serialize({
      id: AdbShellProtocolId.Stdin,
      data: chunk
    }));
  }
  async resize(rows, cols) {
    await this.#writer.write(AdbShellProtocolPacket.serialize({
      id: AdbShellProtocolId.WindowSizeChange,
      // The "correct" format is `${rows}x${cols},${x_pixels}x${y_pixels}`
      // However, according to https://linux.die.net/man/4/tty_ioctl
      // `x_pixels` and `y_pixels` are unused, so always sending `0` should be fine.
      data: encodeUtf8(`${rows}x${cols},0x0\0`)
    }));
  }
  sigint() {
    return this.#writeStdin(new Uint8Array([3]));
  }
  kill() {
    return this.#socket.close();
  }
};

// node_modules/@yume-chan/adb/esm/commands/subprocess/shell/spawner.js
var AdbShellProtocolSpawner = class {
  #spawn;
  constructor(spawn) {
    this.#spawn = spawn;
  }
  spawn(command, signal) {
    signal?.throwIfAborted();
    if (typeof command === "string") {
      command = splitCommand(command);
    }
    return this.#spawn(command, signal);
  }
  async spawnWait(command) {
    const process = await this.spawn(command);
    const [stdout, stderr, exitCode] = await Promise.all([
      process.stdout.pipeThrough(new ConcatBufferStream()),
      process.stderr.pipeThrough(new ConcatBufferStream()),
      process.exited
    ]);
    return { stdout, stderr, exitCode };
  }
  async spawnWaitText(command) {
    const process = await this.spawn(command);
    const [stdout, stderr, exitCode] = await Promise.all([
      process.stdout.pipeThrough(new TextDecoderStream()).pipeThrough(new ConcatStringStream()),
      process.stderr.pipeThrough(new TextDecoderStream()).pipeThrough(new ConcatStringStream()),
      process.exited
    ]);
    return { stdout, stderr, exitCode };
  }
};

// node_modules/@yume-chan/adb/esm/commands/subprocess/shell/service.js
var AdbShellProtocolSubprocessService = class extends AdbShellProtocolSpawner {
  #adb;
  get adb() {
    return this.#adb;
  }
  get isSupported() {
    return this.#adb.canUseFeature(AdbFeature.ShellV2);
  }
  constructor(adb) {
    super(async (command, signal) => {
      const socket = await this.#adb.createSocket(`shell,v2,raw:${command.join(" ")}`);
      if (signal?.aborted) {
        await socket.close();
        throw signal.reason;
      }
      return new AdbShellProtocolProcessImpl(socket, signal);
    });
    this.#adb = adb;
  }
  async pty(options) {
    let service = "shell,v2,pty";
    if (options?.terminalType) {
      service += `,TERM=` + options.terminalType;
    }
    service += ":";
    if (options) {
      if (typeof options.command === "string") {
        service += options.command;
      } else if (Array.isArray(options.command)) {
        service += options.command.join(" ");
      }
    }
    return new AdbShellProtocolPtyProcess(await this.#adb.createSocket(service));
  }
};

// node_modules/@yume-chan/adb/esm/commands/subprocess/service.js
var AdbSubprocessService = class {
  #adb;
  get adb() {
    return this.#adb;
  }
  #noneProtocol;
  get noneProtocol() {
    return this.#noneProtocol;
  }
  #shellProtocol;
  get shellProtocol() {
    return this.#shellProtocol;
  }
  constructor(adb) {
    this.#adb = adb;
    this.#noneProtocol = new AdbNoneProtocolSubprocessService(adb);
    if (adb.canUseFeature(AdbFeature.ShellV2)) {
      this.#shellProtocol = new AdbShellProtocolSubprocessService(adb);
    }
  }
};

// node_modules/@yume-chan/adb/esm/commands/sync/response.js
function encodeAsciiUnchecked(value) {
  const result = new Uint8Array(value.length);
  for (let i = 0; i < value.length; i += 1) {
    result[i] = value.charCodeAt(i);
  }
  return result;
}
// @__NO_SIDE_EFFECTS__
function adbSyncEncodeId(value) {
  const buffer2 = encodeAsciiUnchecked(value);
  return getUint32LittleEndian(buffer2, 0);
}
var AdbSyncResponseId = {
  Entry: /* @__PURE__ */ adbSyncEncodeId("DENT"),
  Entry2: /* @__PURE__ */ adbSyncEncodeId("DNT2"),
  Lstat: /* @__PURE__ */ adbSyncEncodeId("STAT"),
  Stat: /* @__PURE__ */ adbSyncEncodeId("STA2"),
  Lstat2: /* @__PURE__ */ adbSyncEncodeId("LST2"),
  Done: /* @__PURE__ */ adbSyncEncodeId("DONE"),
  Data: /* @__PURE__ */ adbSyncEncodeId("DATA"),
  Ok: /* @__PURE__ */ adbSyncEncodeId("OKAY"),
  Fail: /* @__PURE__ */ adbSyncEncodeId("FAIL")
};
var AdbSyncError = class extends Error {
};
var AdbSyncFailResponse = struct({ message: string(u32) }, {
  littleEndian: true,
  postDeserialize(value) {
    throw new AdbSyncError(value.message);
  }
});
async function adbSyncReadResponse(stream, id, type) {
  if (typeof id === "string") {
    id = /* @__PURE__ */ adbSyncEncodeId(id);
  }
  const buffer2 = await stream.readExactly(4);
  switch (getUint32LittleEndian(buffer2, 0)) {
    case AdbSyncResponseId.Fail:
      await AdbSyncFailResponse.deserialize(stream);
      throw new Error("Unreachable");
    case id:
      return await type.deserialize(stream);
    default:
      throw new Error(`Expected '${id}', but got '${decodeUtf8(buffer2)}'`);
  }
}
async function* adbSyncReadResponses(stream, id, type) {
  if (typeof id === "string") {
    id = /* @__PURE__ */ adbSyncEncodeId(id);
  }
  while (true) {
    const buffer2 = await stream.readExactly(4);
    switch (getUint32LittleEndian(buffer2, 0)) {
      case AdbSyncResponseId.Fail:
        await AdbSyncFailResponse.deserialize(stream);
        unreachable();
      case AdbSyncResponseId.Done:
        await stream.readExactly(type.size);
        return;
      case id:
        yield await type.deserialize(stream);
        break;
      default:
        throw new Error(`Expected '${id}' or '${AdbSyncResponseId.Done}', but got '${decodeUtf8(buffer2)}'`);
    }
  }
}

// node_modules/@yume-chan/adb/esm/commands/sync/request.js
var AdbSyncRequestId = {
  List: adbSyncEncodeId("LIST"),
  ListV2: adbSyncEncodeId("LIS2"),
  Send: adbSyncEncodeId("SEND"),
  SendV2: adbSyncEncodeId("SND2"),
  Lstat: adbSyncEncodeId("STAT"),
  Stat: adbSyncEncodeId("STA2"),
  LstatV2: adbSyncEncodeId("LST2"),
  Data: adbSyncEncodeId("DATA"),
  Done: adbSyncEncodeId("DONE"),
  Receive: adbSyncEncodeId("RECV")
};
var AdbSyncNumberRequest = struct({ id: u32, arg: u32 }, { littleEndian: true });
async function adbSyncWriteRequest(writable, id, value) {
  if (typeof id === "string") {
    id = adbSyncEncodeId(id);
  }
  if (typeof value === "number") {
    await writable.write(AdbSyncNumberRequest.serialize({ id, arg: value }));
    return;
  }
  if (typeof value === "string") {
    value = encodeUtf8(value);
  }
  await writable.write(AdbSyncNumberRequest.serialize({ id, arg: value.length }));
  await writable.write(value);
}

// node_modules/@yume-chan/adb/esm/commands/sync/stat.js
var LinuxFileType = {
  Directory: 4,
  File: 8,
  Link: 10
};
var AdbSyncLstatResponse = struct({ mode: u32, size: u32, mtime: u32 }, {
  littleEndian: true,
  extra: {
    get type() {
      return this.mode >> 12;
    },
    get permission() {
      return this.mode & 4095;
    }
  },
  postDeserialize(value) {
    if (value.mode === 0 && value.size === 0 && value.mtime === 0) {
      throw new Error("lstat error");
    }
    return value;
  }
});
var AdbSyncStatErrorCode = {
  SUCCESS: 0,
  EACCES: 13,
  EEXIST: 17,
  EFAULT: 14,
  EFBIG: 27,
  EINTR: 4,
  EINVAL: 22,
  EIO: 5,
  EISDIR: 21,
  ELOOP: 40,
  EMFILE: 24,
  ENAMETOOLONG: 36,
  ENFILE: 23,
  ENOENT: 2,
  ENOMEM: 12,
  ENOSPC: 28,
  ENOTDIR: 20,
  EOVERFLOW: 75,
  EPERM: 1,
  EROFS: 30,
  ETXTBSY: 26
};
var AdbSyncStatErrorName = /* @__PURE__ */ (() => Object.fromEntries(Object.entries(AdbSyncStatErrorCode).map(([key, value]) => [
  value,
  key
])))();
var AdbSyncStatResponse = struct({
  error: u32(),
  dev: u64,
  ino: u64,
  mode: u32,
  nlink: u32,
  uid: u32,
  gid: u32,
  size: u64,
  atime: u64,
  mtime: u64,
  ctime: u64
}, {
  littleEndian: true,
  extra: {
    get type() {
      return this.mode >> 12;
    },
    get permission() {
      return this.mode & 4095;
    }
  },
  postDeserialize(value) {
    if (value.error) {
      throw new Error(AdbSyncStatErrorName[value.error]);
    }
    return value;
  }
});
async function adbSyncLstat(socket, path, v2) {
  const locked = await socket.lock();
  try {
    if (v2) {
      await adbSyncWriteRequest(locked, AdbSyncRequestId.LstatV2, path);
      return await adbSyncReadResponse(locked, AdbSyncResponseId.Lstat2, AdbSyncStatResponse);
    } else {
      await adbSyncWriteRequest(locked, AdbSyncRequestId.Lstat, path);
      const response = await adbSyncReadResponse(locked, AdbSyncResponseId.Lstat, AdbSyncLstatResponse);
      return {
        mode: response.mode,
        // Convert to `BigInt` to make it compatible with `AdbSyncStatResponse`
        size: BigInt(response.size),
        mtime: BigInt(response.mtime),
        get type() {
          return response.type;
        },
        get permission() {
          return response.permission;
        }
      };
    }
  } finally {
    locked.release();
  }
}
async function adbSyncStat(socket, path) {
  const locked = await socket.lock();
  try {
    await adbSyncWriteRequest(locked, AdbSyncRequestId.Stat, path);
    return await adbSyncReadResponse(locked, AdbSyncResponseId.Stat, AdbSyncStatResponse);
  } finally {
    locked.release();
  }
}

// node_modules/@yume-chan/adb/esm/commands/sync/list.js
var AdbSyncEntryResponse = extend(AdbSyncLstatResponse, {
  name: string(u32)
});
var AdbSyncEntry2Response = extend(AdbSyncStatResponse, {
  name: string(u32)
});
async function* adbSyncOpenDirV2(socket, path) {
  const locked = await socket.lock();
  try {
    await adbSyncWriteRequest(locked, AdbSyncRequestId.ListV2, path);
    for await (const item of adbSyncReadResponses(locked, AdbSyncResponseId.Entry2, AdbSyncEntry2Response)) {
      if (item.error !== AdbSyncStatErrorCode.SUCCESS) {
        continue;
      }
      yield item;
    }
  } finally {
    locked.release();
  }
}
async function* adbSyncOpenDirV1(socket, path) {
  const locked = await socket.lock();
  try {
    await adbSyncWriteRequest(locked, AdbSyncRequestId.List, path);
    for await (const item of adbSyncReadResponses(locked, AdbSyncResponseId.Entry, AdbSyncEntryResponse)) {
      yield item;
    }
  } finally {
    locked.release();
  }
}
async function* adbSyncOpenDir(socket, path, v2) {
  if (v2) {
    yield* adbSyncOpenDirV2(socket, path);
  } else {
    for await (const item of adbSyncOpenDirV1(socket, path)) {
      yield {
        mode: item.mode,
        size: BigInt(item.size),
        mtime: BigInt(item.mtime),
        get type() {
          return item.type;
        },
        get permission() {
          return item.permission;
        },
        name: item.name
      };
    }
  }
}

// node_modules/@yume-chan/adb/esm/commands/sync/pull.js
var AdbSyncDataResponse = struct({ data: buffer(u32) }, { littleEndian: true });
async function* adbSyncPullGenerator(socket, path) {
  const locked = await socket.lock();
  let done = false;
  try {
    await adbSyncWriteRequest(locked, AdbSyncRequestId.Receive, path);
    for await (const packet of adbSyncReadResponses(locked, AdbSyncResponseId.Data, AdbSyncDataResponse)) {
      yield packet.data;
    }
    done = true;
  } catch (e) {
    done = true;
    throw e;
  } finally {
    if (!done) {
      for await (const packet of adbSyncReadResponses(locked, AdbSyncResponseId.Data, AdbSyncDataResponse)) {
        void packet;
      }
    }
    locked.release();
  }
}
function adbSyncPull(socket, path) {
  return ReadableStream.from(adbSyncPullGenerator(socket, path));
}

// node_modules/@yume-chan/adb/esm/commands/sync/push.js
var ADB_SYNC_MAX_PACKET_SIZE = 64 * 1024;
var AdbSyncOkResponse = struct({ unused: u32 }, { littleEndian: true });
async function pipeFileData(locked, file, packetSize, mtime) {
  const abortController = new AbortController();
  file.pipeThrough(new DistributionStream(packetSize, true)).pipeTo(new maybe_consumable_exports.WritableStream({
    write(chunk) {
      return adbSyncWriteRequest(locked, AdbSyncRequestId.Data, chunk);
    }
  }), { signal: abortController.signal }).then(async () => {
    await adbSyncWriteRequest(locked, AdbSyncRequestId.Done, mtime);
    await locked.flush();
  }, NOOP2);
  await adbSyncReadResponse(locked, AdbSyncResponseId.Ok, AdbSyncOkResponse).catch((e) => {
    abortController.abort();
    throw e;
  });
}
async function adbSyncPushV1({ socket, filename, file, type = LinuxFileType.File, permission = 438, mtime = Date.now() / 1e3 | 0, packetSize = ADB_SYNC_MAX_PACKET_SIZE }) {
  const locked = await socket.lock();
  try {
    const mode = type << 12 | permission;
    const pathAndMode = `${filename},${mode.toString()}`;
    await adbSyncWriteRequest(locked, AdbSyncRequestId.Send, pathAndMode);
    await pipeFileData(locked, file, packetSize, mtime);
  } finally {
    locked.release();
  }
}
var AdbSyncSendV2Flags = {
  None: 0,
  Brotli: 1,
  /**
   * 2
   */
  Lz4: 1 << 1,
  /**
   * 4
   */
  Zstd: 1 << 2,
  DryRun: 2147483648
};
var AdbSyncSendV2Request = struct({ id: u32, mode: u32, flags: u32() }, { littleEndian: true });
async function adbSyncPushV2({ socket, filename, file, type = LinuxFileType.File, permission = 438, mtime = Date.now() / 1e3 | 0, packetSize = ADB_SYNC_MAX_PACKET_SIZE, dryRun = false }) {
  const locked = await socket.lock();
  try {
    await adbSyncWriteRequest(locked, AdbSyncRequestId.SendV2, filename);
    const mode = type << 12 | permission;
    let flags = AdbSyncSendV2Flags.None;
    if (dryRun) {
      flags |= AdbSyncSendV2Flags.DryRun;
    }
    await locked.write(AdbSyncSendV2Request.serialize({
      id: AdbSyncRequestId.SendV2,
      mode,
      flags
    }));
    await pipeFileData(locked, file, packetSize, mtime);
  } finally {
    locked.release();
  }
}
function adbSyncPush(options) {
  if (options.v2) {
    return adbSyncPushV2(options);
  }
  if (options.dryRun) {
    throw new Error("dryRun is not supported in v1");
  }
  return adbSyncPushV1(options);
}

// node_modules/@yume-chan/adb/esm/commands/sync/socket.js
var AdbSyncSocketLocked = class {
  #writer;
  #readable;
  #socketLock;
  #writeLock = new AutoResetEvent();
  #combiner;
  get position() {
    return this.#readable.position;
  }
  constructor(writer, readable, bufferSize, lock) {
    this.#writer = writer;
    this.#readable = readable;
    this.#socketLock = lock;
    this.#combiner = new BufferCombiner(bufferSize);
  }
  #write(buffer2) {
    return Consumable.WritableStream.write(this.#writer, buffer2);
  }
  async flush() {
    try {
      await this.#writeLock.wait();
      const buffer2 = this.#combiner.flush();
      if (buffer2) {
        await this.#write(buffer2);
      }
    } finally {
      this.#writeLock.notifyOne();
    }
  }
  async write(data) {
    try {
      await this.#writeLock.wait();
      for (const buffer2 of this.#combiner.push(data)) {
        await this.#write(buffer2);
      }
    } finally {
      this.#writeLock.notifyOne();
    }
  }
  async readExactly(length) {
    await this.flush();
    return await this.#readable.readExactly(length);
  }
  release() {
    this.#combiner.flush();
    this.#socketLock.notifyOne();
  }
  async close() {
    await this.#readable.cancel();
  }
};
var AdbSyncSocket = class {
  #lock = new AutoResetEvent();
  #socket;
  #locked;
  constructor(socket, bufferSize) {
    this.#socket = socket;
    this.#locked = new AdbSyncSocketLocked(socket.writable.getWriter(), new BufferedReadableStream(socket.readable), bufferSize, this.#lock);
  }
  async lock() {
    await this.#lock.wait();
    return this.#locked;
  }
  async close() {
    await this.#locked.close();
    await this.#socket.close();
  }
};

// node_modules/@yume-chan/adb/esm/commands/sync/sync.js
function dirname(path) {
  const end = path.lastIndexOf("/");
  if (end === -1) {
    throw new Error(`Invalid path`);
  }
  if (end === 0) {
    return "/";
  }
  return path.substring(0, end);
}
var AdbSync = class {
  _adb;
  _socket;
  #supportsStat;
  #supportsListV2;
  #fixedPushMkdir;
  #supportsSendReceiveV2;
  #needPushMkdirWorkaround;
  get supportsStat() {
    return this.#supportsStat;
  }
  get supportsListV2() {
    return this.#supportsListV2;
  }
  get fixedPushMkdir() {
    return this.#fixedPushMkdir;
  }
  get supportsSendReceiveV2() {
    return this.#supportsSendReceiveV2;
  }
  get needPushMkdirWorkaround() {
    return this.#needPushMkdirWorkaround;
  }
  constructor(adb, socket) {
    this._adb = adb;
    this._socket = new AdbSyncSocket(socket, adb.maxPayloadSize);
    this.#supportsStat = adb.canUseFeature(AdbFeature.StatV2);
    this.#supportsListV2 = adb.canUseFeature(AdbFeature.ListV2);
    this.#fixedPushMkdir = adb.canUseFeature(AdbFeature.FixedPushMkdir);
    this.#supportsSendReceiveV2 = adb.canUseFeature(AdbFeature.SendReceiveV2);
    this.#needPushMkdirWorkaround = this._adb.canUseFeature(AdbFeature.ShellV2) && !this.fixedPushMkdir;
  }
  /**
   * Gets information of a file or folder.
   *
   * If `path` points to a symbolic link, the returned information is about the link itself (with `type` being `LinuxFileType.Link`).
   */
  async lstat(path) {
    return await adbSyncLstat(this._socket, path, this.#supportsStat);
  }
  /**
   * Gets the information of a file or folder.
   *
   * If `path` points to a symbolic link, it will be resolved and the returned information is about the target (with `type` being `LinuxFileType.File` or `LinuxFileType.Directory`).
   */
  async stat(path) {
    if (!this.#supportsStat) {
      throw new Error("Not supported");
    }
    return await adbSyncStat(this._socket, path);
  }
  /**
   * Checks if `path` is a directory, or a symbolic link to a directory.
   *
   * This uses `lstat` internally, thus works on all Android versions.
   */
  async isDirectory(path) {
    try {
      await this.lstat(path + "/");
      return true;
    } catch {
      return false;
    }
  }
  opendir(path) {
    return adbSyncOpenDir(this._socket, path, this.supportsListV2);
  }
  async readdir(path) {
    const results = [];
    for await (const entry of this.opendir(path)) {
      results.push(entry);
    }
    return results;
  }
  /**
   * Reads the content of a file on device.
   *
   * @param filename The full path of the file on device to read.
   * @returns A `ReadableStream` that contains the file content.
   */
  read(filename) {
    return adbSyncPull(this._socket, filename);
  }
  /**
   * Writes a file on device. If the file name already exists, it will be overwritten.
   *
   * @param options The content and options of the file to write.
   */
  async write(options) {
    if (this.needPushMkdirWorkaround) {
      await this._adb.subprocess.noneProtocol.spawnWait([
        "mkdir",
        "-p",
        escapeArg(dirname(options.filename))
      ]);
    }
    await adbSyncPush({
      v2: this.supportsSendReceiveV2,
      socket: this._socket,
      ...options
    });
  }
  lockSocket() {
    return this._socket.lock();
  }
  dispose() {
    return this._socket.close();
  }
};

// node_modules/@yume-chan/adb/esm/commands/tcpip.js
function parsePort(value) {
  if (!value || value === "0") {
    return void 0;
  }
  return Number.parseInt(value, 10);
}
var AdbTcpIpService = class extends AdbServiceBase {
  async getListenAddresses() {
    const serviceListenAddresses = await this.adb.getProp("service.adb.listen_addrs");
    const servicePort = await this.adb.getProp("service.adb.tcp.port");
    const persistPort = await this.adb.getProp("persist.adb.tcp.port");
    return {
      serviceListenAddresses: serviceListenAddresses != "" ? serviceListenAddresses.split(",") : [],
      servicePort: parsePort(servicePort),
      persistPort: parsePort(persistPort)
    };
  }
  async setPort(port) {
    if (port <= 0) {
      throw new TypeError(`Invalid port ${port}`);
    }
    const output = await this.adb.createSocketAndWait(`tcpip:${port}`);
    if (output !== `restarting in TCP mode port: ${port}
`) {
      throw new Error(output);
    }
    return output;
  }
  async disable() {
    const output = await this.adb.createSocketAndWait("usb:");
    if (output !== "restarting in USB mode\n") {
      throw new Error(output);
    }
    return output;
  }
};

// node_modules/@yume-chan/adb/esm/adb.js
var Adb = class {
  #transport;
  get transport() {
    return this.#transport;
  }
  get serial() {
    return this.#transport.serial;
  }
  get maxPayloadSize() {
    return this.#transport.maxPayloadSize;
  }
  get banner() {
    return this.#transport.banner;
  }
  get disconnected() {
    return this.#transport.disconnected;
  }
  get clientFeatures() {
    return this.#transport.clientFeatures;
  }
  get deviceFeatures() {
    return this.banner.features;
  }
  subprocess;
  power;
  reverse;
  tcpip;
  constructor(transport) {
    this.#transport = transport;
    this.subprocess = new AdbSubprocessService(this);
    this.power = new AdbPower(this);
    this.reverse = new AdbReverseService(this);
    this.tcpip = new AdbTcpIpService(this);
  }
  canUseFeature(feature) {
    return this.clientFeatures.includes(feature) && this.deviceFeatures.includes(feature);
  }
  /**
   * Creates a new ADB Socket to the specified service or socket address.
   */
  async createSocket(service) {
    return this.#transport.connect(service);
  }
  async createSocketAndWait(service) {
    const socket = await this.createSocket(service);
    return await socket.readable.pipeThrough(new TextDecoderStream()).pipeThrough(new ConcatStringStream());
  }
  getProp(key) {
    return this.subprocess.noneProtocol.spawnWaitText(["getprop", key]).then((output) => output.trim());
  }
  rm(filenames, options) {
    const args = ["rm"];
    if (options?.recursive) {
      args.push("-r");
    }
    if (options?.force) {
      args.push("-f");
    }
    if (Array.isArray(filenames)) {
      for (const filename of filenames) {
        args.push(escapeArg(filename));
      }
    } else {
      args.push(escapeArg(filenames));
    }
    args.push("</dev/null");
    return this.subprocess.noneProtocol.spawnWaitText(args);
  }
  async sync() {
    const socket = await this.createSocket("sync:");
    return new AdbSync(this, socket);
  }
  async framebuffer() {
    return framebuffer(this);
  }
  async close() {
    await this.#transport.close();
  }
};

// node_modules/@yume-chan/adb/esm/banner.js
var AdbBannerKey = {
  Product: "ro.product.name",
  Model: "ro.product.model",
  Device: "ro.product.device",
  Features: "features"
};
var AdbBanner = class _AdbBanner {
  static parse(banner) {
    let state;
    let product;
    let model;
    let device;
    let features = [];
    const pieces = banner.split("::");
    if (pieces.length > 1) {
      state = pieces[0].trim() || void 0;
      const props = pieces[1];
      for (const prop of props.split(";")) {
        if (!prop) {
          continue;
        }
        const keyValue = prop.split("=");
        if (keyValue.length !== 2) {
          continue;
        }
        const [key, value] = keyValue;
        switch (key) {
          case AdbBannerKey.Product:
            product = value;
            break;
          case AdbBannerKey.Model:
            model = value;
            break;
          case AdbBannerKey.Device:
            device = value;
            break;
          case AdbBannerKey.Features:
            features = value.split(",");
            break;
        }
      }
    }
    return new _AdbBanner(state, product, model, device, features);
  }
  #state;
  get state() {
    return this.#state;
  }
  #product;
  get product() {
    return this.#product;
  }
  #model;
  get model() {
    return this.#model;
  }
  #device;
  get device() {
    return this.#device;
  }
  #features = [];
  get features() {
    return this.#features;
  }
  // eslint-disable-next-line @typescript-eslint/max-params
  constructor(state, product, model, device, features) {
    this.#state = state;
    this.#product = product;
    this.#model = model;
    this.#device = device;
    this.#features = features;
  }
};

// node_modules/@yume-chan/adb/esm/daemon/crypto.js
function getBigUint(array, byteOffset, length) {
  let result = 0n;
  for (let j = 0; j < length % 8; j += 1) {
    result = result << 8n | BigInt(array[byteOffset + j]);
  }
  for (let i = byteOffset + length % 8; i < byteOffset + length; i += 8) {
    result <<= 64n;
    const value = getUint64BigEndian(array, i);
    result |= value;
  }
  return result;
}
function setBigUint(array, byteOffset, length, value, littleEndian) {
  if (littleEndian) {
    while (value > 0n) {
      setInt64LittleEndian(array, byteOffset, value);
      byteOffset += 8;
      value >>= 64n;
    }
  } else {
    let position = byteOffset + length - 8;
    while (value > 0n) {
      setInt64BigEndian(array, position, value);
      position -= 8;
      value >>= 64n;
    }
  }
}
function derHeader(data, offset) {
  offset = offset + 1;
  let length = data[offset];
  offset += 1;
  if (length & 128) {
    const lengthBytes = length & 127;
    length = 0;
    for (let i = 0; i < lengthBytes; i += 1) {
      length = length << 8 | data[offset];
      offset += 1;
    }
  }
  return { offset, length };
}
function rsaParsePrivateKey(key) {
  let offset = derHeader(key, 0).offset;
  let header = derHeader(key, offset);
  offset = header.offset + header.length;
  header = derHeader(key, offset);
  offset = header.offset + header.length;
  offset = derHeader(key, offset).offset;
  offset = derHeader(key, offset).offset;
  header = derHeader(key, offset);
  offset = header.offset + header.length;
  const nHeader = derHeader(key, offset);
  offset = nHeader.offset + nHeader.length;
  const eHeader = derHeader(key, offset);
  offset = eHeader.offset + eHeader.length;
  const dHeader = derHeader(key, offset);
  const n = getBigUint(key, nHeader.offset, nHeader.length);
  const d = getBigUint(key, dHeader.offset, dHeader.length);
  return [n, d];
}
function nonNegativeMod(m, d) {
  const r = m % d;
  if (r > 0) {
    return r;
  }
  return r + (d > 0 ? d : -d);
}
function modInverse(a, m) {
  a = nonNegativeMod(a, m);
  if (!a || m < 2) {
    return NaN;
  }
  const s = [];
  let b = m;
  while (b) {
    [a, b] = [b, a % b];
    s.push({ a, b });
  }
  if (a !== 1) {
    return NaN;
  }
  let x = 1;
  let y = 0;
  for (let i = s.length - 2; i >= 0; i -= 1) {
    [x, y] = [y, x - y * Math.floor(s[i].a / s[i].b)];
  }
  return nonNegativeMod(y, m);
}
var ModulusLengthInBytes = 2048 / 8;
var ModulusLengthInWords = ModulusLengthInBytes / 4;
function adbGetPublicKeySize() {
  return 4 + 4 + ModulusLengthInBytes + ModulusLengthInBytes + 4;
}
function adbGeneratePublicKey(privateKey, output) {
  let outputType;
  const outputLength = adbGetPublicKeySize();
  if (!output) {
    output = new Uint8Array(outputLength);
    outputType = "Uint8Array";
  } else {
    if (output.length < outputLength) {
      throw new TypeError("output buffer is too small");
    }
    outputType = "number";
  }
  const outputView = new DataView(output.buffer, output.byteOffset, output.length);
  let outputOffset = 0;
  outputView.setUint32(outputOffset, ModulusLengthInWords, true);
  outputOffset += 4;
  const [n] = rsaParsePrivateKey(privateKey);
  const n0inv = -modInverse(Number(n % 2n ** 32n), 2 ** 32);
  outputView.setInt32(outputOffset, n0inv, true);
  outputOffset += 4;
  setBigUint(output, outputOffset, ModulusLengthInBytes, n, true);
  outputOffset += ModulusLengthInBytes;
  const rr = 2n ** 4096n % n;
  setBigUint(output, outputOffset, ModulusLengthInBytes, rr, true);
  outputOffset += ModulusLengthInBytes;
  outputView.setUint32(outputOffset, 65537, true);
  if (outputType === "Uint8Array") {
    return output;
  } else {
    return outputLength;
  }
}
function powMod(base, exponent, modulus) {
  if (modulus === 1n) {
    return 0n;
  }
  let r = 1n;
  base = base % modulus;
  while (exponent > 0n) {
    if (BigInt.asUintN(1, exponent) === 1n) {
      r = r * base % modulus;
    }
    base = base * base % modulus;
    exponent >>= 1n;
  }
  return r;
}
var SHA1_DIGEST_LENGTH = 20;
var ASN1_SEQUENCE = 48;
var ASN1_OCTET_STRING = 4;
var ASN1_NULL = 5;
var ASN1_OID = 6;
var SHA1_DIGEST_INFO = new Uint8Array([
  ASN1_SEQUENCE,
  13 + SHA1_DIGEST_LENGTH,
  ASN1_SEQUENCE,
  9,
  // SHA-1 (1 3 14 3 2 26)
  ASN1_OID,
  5,
  1 * 40 + 3,
  14,
  3,
  2,
  26,
  ASN1_NULL,
  0,
  ASN1_OCTET_STRING,
  SHA1_DIGEST_LENGTH
]);
function rsaSign(privateKey, data) {
  const [n, d] = rsaParsePrivateKey(privateKey);
  const padded = new Uint8Array(256);
  let index = 0;
  padded[index] = 0;
  index += 1;
  padded[index] = 1;
  index += 1;
  const fillLength = padded.length - SHA1_DIGEST_INFO.length - data.length - 1;
  while (index < fillLength) {
    padded[index] = 255;
    index += 1;
  }
  padded[index] = 0;
  index += 1;
  padded.set(SHA1_DIGEST_INFO, index);
  index += SHA1_DIGEST_INFO.length;
  padded.set(data, index);
  const signature = powMod(getBigUint(padded, 0, padded.length), d, n);
  setBigUint(padded, 0, padded.length, signature, false);
  return padded;
}

// node_modules/@yume-chan/adb/esm/daemon/packet.js
var AdbCommand = {
  Auth: 1213486401,
  // 'AUTH'
  Close: 1163086915,
  // 'CLSE'
  Connect: 1314410051,
  // 'CNXN'
  Okay: 1497451343,
  // 'OKAY'
  Open: 1313165391,
  // 'OPEN'
  Write: 1163154007
  // 'WRTE'
};
var AdbPacketHeader = struct({
  command: u32,
  arg0: u32,
  arg1: u32,
  payloadLength: u32,
  checksum: u32,
  magic: s32
}, { littleEndian: true });
var AdbPacket = extend(AdbPacketHeader, {
  payload: buffer("payloadLength")
});
function calculateChecksum(payload) {
  return payload.reduce((result, item) => result + item, 0);
}
var AdbPacketSerializeStream = class extends TransformStream {
  constructor() {
    const headerBuffer = new Uint8Array(AdbPacketHeader.size);
    super({
      transform: async (chunk, controller) => {
        await chunk.tryConsume(async (chunk2) => {
          const init = chunk2;
          init.payloadLength = init.payload.length;
          AdbPacketHeader.serialize(init, headerBuffer);
          await Consumable.ReadableStream.enqueue(controller, headerBuffer);
          if (init.payloadLength) {
            await Consumable.ReadableStream.enqueue(controller, init.payload);
          }
        });
      }
    });
  }
};

// node_modules/@yume-chan/adb/esm/daemon/auth.js
var AdbAuthType = {
  Token: 1,
  Signature: 2,
  PublicKey: 3
};
var AdbSignatureAuthenticator = async function* (credentialStore2, getNextRequest) {
  for await (const key of credentialStore2.iterateKeys()) {
    const packet = await getNextRequest();
    if (packet.arg0 !== AdbAuthType.Token) {
      return;
    }
    const signature = rsaSign(key.buffer, packet.payload);
    yield {
      command: AdbCommand.Auth,
      arg0: AdbAuthType.Signature,
      arg1: 0,
      payload: signature
    };
  }
};
var AdbPublicKeyAuthenticator = async function* (credentialStore2, getNextRequest) {
  const packet = await getNextRequest();
  if (packet.arg0 !== AdbAuthType.Token) {
    return;
  }
  let privateKey;
  for await (const key of credentialStore2.iterateKeys()) {
    privateKey = key;
    break;
  }
  if (!privateKey) {
    privateKey = await credentialStore2.generateKey();
  }
  const publicKeyLength = adbGetPublicKeySize();
  const [publicKeyBase64Length] = calculateBase64EncodedLength(publicKeyLength);
  const nameBuffer = privateKey.name?.length ? encodeUtf8(privateKey.name) : EmptyUint8Array;
  const publicKeyBuffer = new Uint8Array(publicKeyBase64Length + (nameBuffer.length ? nameBuffer.length + 1 : 0) + // Space character + name
  1);
  adbGeneratePublicKey(privateKey.buffer, publicKeyBuffer);
  encodeBase64(publicKeyBuffer.subarray(0, publicKeyLength), publicKeyBuffer);
  if (nameBuffer.length) {
    publicKeyBuffer[publicKeyBase64Length] = 32;
    publicKeyBuffer.set(nameBuffer, publicKeyBase64Length + 1);
  }
  yield {
    command: AdbCommand.Auth,
    arg0: AdbAuthType.PublicKey,
    arg1: 0,
    payload: publicKeyBuffer
  };
};
var ADB_DEFAULT_AUTHENTICATORS = [
  AdbSignatureAuthenticator,
  AdbPublicKeyAuthenticator
];
var AdbAuthenticationProcessor = class {
  authenticators;
  #credentialStore;
  #pendingRequest = new PromiseResolver();
  #iterator;
  constructor(authenticators, credentialStore2) {
    this.authenticators = authenticators;
    this.#credentialStore = credentialStore2;
  }
  #getNextRequest = () => {
    return this.#pendingRequest.promise;
  };
  async *#invokeAuthenticator() {
    for (const authenticator of this.authenticators) {
      for await (const packet of authenticator(this.#credentialStore, this.#getNextRequest)) {
        this.#pendingRequest = new PromiseResolver();
        yield packet;
      }
    }
  }
  async process(packet) {
    if (!this.#iterator) {
      this.#iterator = this.#invokeAuthenticator();
    }
    this.#pendingRequest.resolve(packet);
    const result = await this.#iterator.next();
    if (result.done) {
      throw new Error("No authenticator can handle the request");
    }
    return result.value;
  }
  dispose() {
    void this.#iterator?.return?.();
  }
};

// node_modules/@yume-chan/adb/esm/daemon/socket.js
var AdbDaemonSocketController = class {
  #dispatcher;
  localId;
  remoteId;
  localCreated;
  service;
  #readable;
  #readableController;
  get readable() {
    return this.#readable;
  }
  #writableController;
  writable;
  #closed = false;
  #closedPromise = new PromiseResolver();
  get closed() {
    return this.#closedPromise.promise;
  }
  #socket;
  get socket() {
    return this.#socket;
  }
  #availableWriteBytesChanged;
  /**
   * When delayed ack is disabled, returns `Infinity` if the socket is ready to write
   * (exactly one packet can be written no matter how large it is), or `-1` if the socket
   * is waiting for ack message.
   *
   * When delayed ack is enabled, returns a non-negative finite number indicates the number of
   * bytes that can be written to the socket before waiting for ack message.
   */
  #availableWriteBytes = 0;
  constructor(options) {
    this.#dispatcher = options.dispatcher;
    this.localId = options.localId;
    this.remoteId = options.remoteId;
    this.localCreated = options.localCreated;
    this.service = options.service;
    this.#readable = new PushReadableStream((controller) => {
      this.#readableController = controller;
    });
    this.writable = new maybe_consumable_exports.WritableStream({
      start: (controller) => {
        this.#writableController = controller;
        controller.signal.addEventListener("abort", () => {
          this.#availableWriteBytesChanged?.reject(controller.signal.reason);
        });
      },
      write: async (data) => {
        const size = data.length;
        const chunkSize = this.#dispatcher.options.maxPayloadSize;
        for (let start = 0, end = chunkSize; start < size; start = end, end += chunkSize) {
          const chunk = data.subarray(start, end);
          await this.#writeChunk(chunk);
        }
      }
    });
    this.#socket = new AdbDaemonSocket(this);
    this.#availableWriteBytes = options.availableWriteBytes;
  }
  async #writeChunk(data) {
    const length = data.length;
    while (this.#availableWriteBytes < length) {
      const resolver = new PromiseResolver();
      this.#availableWriteBytesChanged = resolver;
      await resolver.promise;
    }
    if (this.#availableWriteBytes === Infinity) {
      this.#availableWriteBytes = -1;
    } else {
      this.#availableWriteBytes -= length;
    }
    await this.#dispatcher.sendPacket(AdbCommand.Write, this.localId, this.remoteId, data);
  }
  async enqueue(data) {
    await this.#readableController.enqueue(data);
  }
  ack(bytes) {
    this.#availableWriteBytes += bytes;
    this.#availableWriteBytesChanged?.resolve();
  }
  async close() {
    if (this.#closed) {
      return;
    }
    this.#closed = true;
    this.#availableWriteBytesChanged?.reject(new Error("Socket closed"));
    try {
      this.#writableController.error(new Error("Socket closed"));
    } catch {
    }
    await this.#dispatcher.sendPacket(AdbCommand.Close, this.localId, this.remoteId, EmptyUint8Array);
  }
  dispose() {
    this.#readableController.close();
    this.#closedPromise.resolve(void 0);
  }
};
var AdbDaemonSocket = class {
  #controller;
  get localId() {
    return this.#controller.localId;
  }
  get remoteId() {
    return this.#controller.remoteId;
  }
  get localCreated() {
    return this.#controller.localCreated;
  }
  get service() {
    return this.#controller.service;
  }
  get readable() {
    return this.#controller.readable;
  }
  get writable() {
    return this.#controller.writable;
  }
  get closed() {
    return this.#controller.closed;
  }
  constructor(controller) {
    this.#controller = controller;
  }
  close() {
    return this.#controller.close();
  }
};

// node_modules/@yume-chan/adb/esm/daemon/dispatcher.js
var AdbPacketDispatcher = class {
  // ADB socket id starts from 1
  // (0 means open failed)
  #initializers = new AsyncOperationManager(1);
  /**
   * Socket local ID to the socket controller.
   */
  #sockets = /* @__PURE__ */ new Map();
  #writer;
  options;
  #closed = false;
  #disconnected = new PromiseResolver();
  get disconnected() {
    return this.#disconnected.promise;
  }
  #incomingSocketHandlers = /* @__PURE__ */ new Map();
  #readAbortController = new AbortController();
  constructor(connection, options) {
    this.options = options;
    if (this.options.initialDelayedAckBytes < 0) {
      this.options.initialDelayedAckBytes = 0;
    }
    connection.readable.pipeTo(new WritableStream({
      write: async (packet, controller) => {
        switch (packet.command) {
          case AdbCommand.Close:
            await this.#handleClose(packet);
            break;
          case AdbCommand.Okay:
            this.#handleOkay(packet);
            break;
          case AdbCommand.Open:
            await this.#handleOpen(packet);
            break;
          case AdbCommand.Write:
            this.#handleWrite(packet).catch((e) => {
              controller.error(e);
            });
            break;
          default:
            throw new Error(`Unknown command: ${packet.command.toString(16)}`);
        }
      }
    }), {
      preventCancel: options.preserveConnection ?? false,
      signal: this.#readAbortController.signal
    }).then(() => {
      this.#dispose();
    }, (e) => {
      if (!this.#closed) {
        this.#disconnected.reject(e);
      }
      this.#dispose();
    });
    this.#writer = connection.writable.getWriter();
  }
  async #handleClose(packet) {
    if (packet.arg0 === 0 && this.#initializers.reject(packet.arg1, new Error("Socket open failed"))) {
      return;
    }
    const socket = this.#sockets.get(packet.arg1);
    if (socket) {
      await socket.close();
      socket.dispose();
      this.#sockets.delete(packet.arg1);
      return;
    }
  }
  #handleOkay(packet) {
    let ackBytes;
    if (this.options.initialDelayedAckBytes !== 0) {
      if (packet.payload.length !== 4) {
        throw new Error("Invalid OKAY packet. Payload size should be 4");
      }
      ackBytes = getUint32LittleEndian(packet.payload, 0);
    } else {
      if (packet.payload.length !== 0) {
        throw new Error("Invalid OKAY packet. Payload size should be 0");
      }
      ackBytes = Infinity;
    }
    if (this.#initializers.resolve(packet.arg1, {
      remoteId: packet.arg0,
      availableWriteBytes: ackBytes
    })) {
      return;
    }
    const socket = this.#sockets.get(packet.arg1);
    if (socket) {
      socket.ack(ackBytes);
      return;
    }
    void this.sendPacket(AdbCommand.Close, packet.arg1, packet.arg0, EmptyUint8Array);
  }
  #sendOkay(localId, remoteId, ackBytes) {
    let payload;
    if (this.options.initialDelayedAckBytes !== 0) {
      payload = new Uint8Array(4);
      setUint32LittleEndian(payload, 0, ackBytes);
    } else {
      payload = EmptyUint8Array;
    }
    return this.sendPacket(AdbCommand.Okay, localId, remoteId, payload);
  }
  async #handleOpen(packet) {
    const [localId] = this.#initializers.add();
    this.#initializers.resolve(localId, void 0);
    const remoteId = packet.arg0;
    let availableWriteBytes = packet.arg1;
    let service = decodeUtf8(packet.payload);
    if (service.endsWith("\0")) {
      service = service.substring(0, service.length - 1);
    }
    if (this.options.initialDelayedAckBytes === 0) {
      if (availableWriteBytes !== 0) {
        throw new Error("Invalid OPEN packet. arg1 should be 0");
      }
      availableWriteBytes = Infinity;
    } else {
      if (availableWriteBytes === 0) {
        throw new Error("Invalid OPEN packet. arg1 should be greater than 0");
      }
    }
    const handler = this.#incomingSocketHandlers.get(service);
    if (!handler) {
      await this.sendPacket(AdbCommand.Close, 0, remoteId, EmptyUint8Array);
      return;
    }
    const controller = new AdbDaemonSocketController({
      dispatcher: this,
      localId,
      remoteId,
      localCreated: false,
      service,
      availableWriteBytes
    });
    try {
      await handler(controller.socket);
      this.#sockets.set(localId, controller);
      await this.#sendOkay(localId, remoteId, this.options.initialDelayedAckBytes);
    } catch {
      await this.sendPacket(AdbCommand.Close, 0, remoteId, EmptyUint8Array);
    }
  }
  async #handleWrite(packet) {
    const socket = this.#sockets.get(packet.arg1);
    if (!socket) {
      throw new Error(`Unknown local socket id: ${packet.arg1}`);
    }
    let handled = false;
    const promises = [
      (async () => {
        await socket.enqueue(packet.payload);
        await this.#sendOkay(packet.arg1, packet.arg0, packet.payload.length);
        handled = true;
      })()
    ];
    if (this.options.readTimeLimit) {
      promises.push((async () => {
        await delay(this.options.readTimeLimit);
        if (!handled) {
          throw new Error(`readable of \`${socket.service}\` has stalled for ${this.options.readTimeLimit} milliseconds`);
        }
      })());
    }
    await Promise.race(promises);
  }
  async createSocket(service) {
    if (this.options.appendNullToServiceString) {
      service += "\0";
    }
    const [localId, initializer] = this.#initializers.add();
    await this.sendPacket(AdbCommand.Open, localId, this.options.initialDelayedAckBytes, service);
    const { remoteId, availableWriteBytes } = await initializer;
    const controller = new AdbDaemonSocketController({
      dispatcher: this,
      localId,
      remoteId,
      localCreated: true,
      service,
      availableWriteBytes
    });
    this.#sockets.set(localId, controller);
    return controller.socket;
  }
  addReverseTunnel(service, handler) {
    this.#incomingSocketHandlers.set(service, handler);
  }
  removeReverseTunnel(address) {
    this.#incomingSocketHandlers.delete(address);
  }
  clearReverseTunnels() {
    this.#incomingSocketHandlers.clear();
  }
  async sendPacket(command, arg0, arg1, payload) {
    if (typeof payload === "string") {
      payload = encodeUtf8(payload);
    }
    if (payload.length > this.options.maxPayloadSize) {
      throw new TypeError("payload too large");
    }
    await Consumable.WritableStream.write(this.#writer, {
      command,
      arg0,
      arg1,
      payload,
      checksum: this.options.calculateChecksum ? calculateChecksum(payload) : 0,
      magic: command ^ 4294967295
    });
  }
  async close() {
    await Promise.all(Array.from(this.#sockets.values(), (socket) => socket.close()));
    this.#closed = true;
    this.#readAbortController.abort();
    if (this.options.preserveConnection) {
      this.#writer.releaseLock();
    } else {
      await this.#writer.close();
    }
  }
  #dispose() {
    for (const socket of this.#sockets.values()) {
      socket.dispose();
    }
    this.#disconnected.resolve();
  }
};

// node_modules/@yume-chan/adb/esm/daemon/transport.js
var ADB_DAEMON_VERSION_OMIT_CHECKSUM = 16777217;
var ADB_DAEMON_DEFAULT_FEATURES = /* @__PURE__ */ (() => [
  AdbFeature.ShellV2,
  AdbFeature.Cmd,
  AdbFeature.StatV2,
  AdbFeature.ListV2,
  AdbFeature.FixedPushMkdir,
  "apex",
  AdbFeature.Abb,
  // only tells the client the symlink timestamp issue in `adb push --sync` has been fixed.
  // No special handling required.
  "fixed_push_symlink_timestamp",
  AdbFeature.AbbExec,
  "remount_shell",
  "track_app",
  AdbFeature.SendReceiveV2,
  "sendrecv_v2_brotli",
  "sendrecv_v2_lz4",
  "sendrecv_v2_zstd",
  "sendrecv_v2_dry_run_send",
  AdbFeature.DelayedAck
])();
var ADB_DAEMON_DEFAULT_INITIAL_PAYLOAD_SIZE = 32 * 1024 * 1024;
var AdbDaemonTransport = class _AdbDaemonTransport {
  /**
   * Authenticate with the ADB Daemon and create a new transport.
   */
  static async authenticate({ serial, connection, credentialStore: credentialStore2, authenticators = ADB_DEFAULT_AUTHENTICATORS, features = ADB_DAEMON_DEFAULT_FEATURES, initialDelayedAckBytes = ADB_DAEMON_DEFAULT_INITIAL_PAYLOAD_SIZE, ...options }) {
    let version = 16777217;
    let maxPayloadSize = 1024 * 1024;
    const resolver = new PromiseResolver();
    const authProcessor = new AdbAuthenticationProcessor(authenticators, credentialStore2);
    const abortController = new AbortController();
    const pipe = connection.readable.pipeTo(new WritableStream({
      async write(packet) {
        switch (packet.command) {
          case AdbCommand.Connect:
            version = Math.min(version, packet.arg0);
            maxPayloadSize = Math.min(maxPayloadSize, packet.arg1);
            resolver.resolve(decodeUtf8(packet.payload));
            break;
          case AdbCommand.Auth: {
            const response = await authProcessor.process(packet);
            await sendPacket(response);
            break;
          }
          default:
            break;
        }
      }
    }), {
      // Don't cancel the source ReadableStream on AbortSignal abort.
      preventCancel: true,
      signal: abortController.signal
    }).then(() => {
      resolver.reject(new Error("Connection closed unexpectedly"));
    }, (e) => {
      resolver.reject(e);
    });
    const writer = connection.writable.getWriter();
    async function sendPacket(init) {
      init.checksum = calculateChecksum(init.payload);
      init.magic = init.command ^ 4294967295;
      await Consumable.WritableStream.write(writer, init);
    }
    const actualFeatures = features.slice();
    if (initialDelayedAckBytes <= 0) {
      const index = features.indexOf(AdbFeature.DelayedAck);
      if (index !== -1) {
        actualFeatures.splice(index, 1);
      }
    }
    let banner;
    try {
      await sendPacket({
        command: AdbCommand.Connect,
        arg0: version,
        arg1: maxPayloadSize,
        // The terminating `;` is required in formal definition
        // But ADB daemon (all versions) can still work without it
        payload: encodeUtf8(`host::features=${actualFeatures.join(",")}`)
      });
      banner = await resolver.promise;
    } finally {
      abortController.abort();
      writer.releaseLock();
      await pipe;
    }
    return new _AdbDaemonTransport({
      serial,
      connection,
      version,
      maxPayloadSize,
      banner,
      features: actualFeatures,
      initialDelayedAckBytes,
      ...options
    });
  }
  #connection;
  get connection() {
    return this.#connection;
  }
  #dispatcher;
  #serial;
  get serial() {
    return this.#serial;
  }
  #protocolVersion;
  get protocolVersion() {
    return this.#protocolVersion;
  }
  get maxPayloadSize() {
    return this.#dispatcher.options.maxPayloadSize;
  }
  #banner;
  get banner() {
    return this.#banner;
  }
  get disconnected() {
    return this.#dispatcher.disconnected;
  }
  #clientFeatures;
  get clientFeatures() {
    return this.#clientFeatures;
  }
  constructor({ serial, connection, version, banner, features = ADB_DAEMON_DEFAULT_FEATURES, initialDelayedAckBytes, ...options }) {
    this.#serial = serial;
    this.#connection = connection;
    this.#banner = AdbBanner.parse(banner);
    this.#clientFeatures = features;
    if (features.includes(AdbFeature.DelayedAck)) {
      if (initialDelayedAckBytes <= 0) {
        throw new TypeError("`initialDelayedAckBytes` must be greater than 0 when DelayedAck feature is enabled.");
      }
      if (!this.#banner.features.includes(AdbFeature.DelayedAck)) {
        initialDelayedAckBytes = 0;
      }
    } else {
      initialDelayedAckBytes = 0;
    }
    let calculateChecksum2;
    let appendNullToServiceString;
    if (version >= ADB_DAEMON_VERSION_OMIT_CHECKSUM) {
      calculateChecksum2 = false;
      appendNullToServiceString = false;
    } else {
      calculateChecksum2 = true;
      appendNullToServiceString = true;
    }
    this.#dispatcher = new AdbPacketDispatcher(connection, {
      calculateChecksum: calculateChecksum2,
      appendNullToServiceString,
      initialDelayedAckBytes,
      ...options
    });
    this.#protocolVersion = version;
  }
  connect(service) {
    return this.#dispatcher.createSocket(service);
  }
  addReverseTunnel(handler, address) {
    if (!address) {
      const id = Math.random().toString().substring(2);
      address = `localabstract:reverse_${id}`;
    }
    this.#dispatcher.addReverseTunnel(address, handler);
    return address;
  }
  removeReverseTunnel(address) {
    this.#dispatcher.removeReverseTunnel(address);
  }
  clearReverseTunnels() {
    this.#dispatcher.clearReverseTunnels();
  }
  close() {
    return this.#dispatcher.close();
  }
};

// node_modules/@yume-chan/adb/esm/server/observer.js
function unorderedRemove(array, index) {
  if (index < 0 || index >= array.length) {
    return;
  }
  array[index] = array[array.length - 1];
  array.length -= 1;
}

// node_modules/@yume-chan/adb-daemon-webusb/esm/error.js
var DeviceBusyError = class extends Error {
  constructor(cause) {
    super("The device is already in used by another program", {
      cause
    });
  }
};

// node_modules/@yume-chan/adb-daemon-webusb/esm/utils.js
function isErrorName(e, name) {
  return typeof e === "object" && e !== null && "name" in e && e.name === name;
}
function isUsbInterfaceFilter(filter) {
  return filter.classCode !== void 0 && filter.subclassCode !== void 0 && filter.protocolCode !== void 0;
}
function matchUsbInterfaceFilter(alternate, filter) {
  return alternate.interfaceClass === filter.classCode && alternate.interfaceSubclass === filter.subclassCode && alternate.interfaceProtocol === filter.protocolCode;
}
function findUsbInterface(device, filter) {
  for (const configuration of device.configurations) {
    for (const interface_ of configuration.interfaces) {
      for (const alternate of interface_.alternates) {
        if (matchUsbInterfaceFilter(alternate, filter)) {
          return { configuration, interface_, alternate };
        }
      }
    }
  }
  return void 0;
}
function padNumber(value) {
  return value.toString(16).padStart(4, "0");
}
function getSerialNumber(device) {
  if (device.serialNumber) {
    return device.serialNumber;
  }
  return padNumber(device.vendorId) + "x" + padNumber(device.productId);
}
function findUsbEndpoints(endpoints) {
  if (endpoints.length === 0) {
    throw new TypeError("No endpoints given");
  }
  let inEndpoint;
  let outEndpoint;
  for (const endpoint of endpoints) {
    switch (endpoint.direction) {
      case "in":
        inEndpoint = endpoint;
        if (outEndpoint) {
          return { inEndpoint, outEndpoint };
        }
        break;
      case "out":
        outEndpoint = endpoint;
        if (inEndpoint) {
          return { inEndpoint, outEndpoint };
        }
        break;
    }
  }
  if (!inEndpoint) {
    throw new TypeError("No input endpoint found.");
  }
  if (!outEndpoint) {
    throw new TypeError("No output endpoint found.");
  }
  throw new Error("unreachable");
}
function matchFilter(device, filter) {
  if (filter.vendorId !== void 0 && device.vendorId !== filter.vendorId) {
    return false;
  }
  if (filter.productId !== void 0 && device.productId !== filter.productId) {
    return false;
  }
  if (filter.serialNumber !== void 0 && getSerialNumber(device) !== filter.serialNumber) {
    return false;
  }
  if (isUsbInterfaceFilter(filter)) {
    return findUsbInterface(device, filter) || false;
  }
  return true;
}
function matchFilters(device, filters, exclusionFilters) {
  if (exclusionFilters && exclusionFilters.length > 0) {
    if (matchFilters(device, exclusionFilters)) {
      return false;
    }
  }
  for (const filter of filters) {
    const result = matchFilter(device, filter);
    if (result) {
      return result;
    }
  }
  return false;
}

// node_modules/@yume-chan/adb-daemon-webusb/esm/device.js
var AdbDefaultInterfaceFilter = {
  classCode: 255,
  subclassCode: 66,
  protocolCode: 1
};
function mergeDefaultAdbInterfaceFilter(filters) {
  if (!filters || filters.length === 0) {
    return [AdbDefaultInterfaceFilter];
  } else {
    return filters.map((filter) => ({
      ...filter,
      classCode: filter.classCode ?? AdbDefaultInterfaceFilter.classCode,
      subclassCode: filter.subclassCode ?? AdbDefaultInterfaceFilter.subclassCode,
      protocolCode: filter.protocolCode ?? AdbDefaultInterfaceFilter.protocolCode
    }));
  }
}
var AdbDaemonWebUsbConnection = class {
  #device;
  get device() {
    return this.#device;
  }
  #inEndpoint;
  get inEndpoint() {
    return this.#inEndpoint;
  }
  #outEndpoint;
  get outEndpoint() {
    return this.#outEndpoint;
  }
  #readable;
  get readable() {
    return this.#readable;
  }
  #writable;
  get writable() {
    return this.#writable;
  }
  constructor(device, inEndpoint, outEndpoint, usbManager) {
    this.#device = device;
    this.#inEndpoint = inEndpoint;
    this.#outEndpoint = outEndpoint;
    let closed2 = false;
    const duplex = new DuplexStreamFactory({
      close: async () => {
        try {
          closed2 = true;
          await device.raw.close();
        } catch {
        }
      },
      dispose: () => {
        closed2 = true;
        usbManager.removeEventListener("disconnect", handleUsbDisconnect);
      }
    });
    function handleUsbDisconnect(e) {
      if (e.device === device.raw) {
        duplex.dispose().catch(unreachable);
      }
    }
    usbManager.addEventListener("disconnect", handleUsbDisconnect);
    this.#readable = duplex.wrapReadable(new ReadableStream({
      pull: async (controller) => {
        const packet = await this.#transferIn();
        if (packet) {
          controller.enqueue(packet);
        } else {
          controller.close();
        }
      }
    }, { highWaterMark: 0 }));
    const zeroMask = outEndpoint.packetSize - 1;
    this.#writable = pipeFrom(duplex.createWritable(new maybe_consumable_exports.WritableStream({
      write: async (chunk) => {
        try {
          await device.raw.transferOut(outEndpoint.endpointNumber, toLocalUint8Array(chunk));
          if (zeroMask && (chunk.length & zeroMask) === 0) {
            await device.raw.transferOut(outEndpoint.endpointNumber, EmptyUint8Array);
          }
        } catch (e) {
          if (closed2) {
            return;
          }
          throw e;
        }
      }
    })), new AdbPacketSerializeStream());
  }
  async #transferIn() {
    try {
      while (true) {
        const result = await this.#device.raw.transferIn(this.#inEndpoint.endpointNumber, this.#inEndpoint.packetSize);
        if (result.data.byteLength !== 24) {
          continue;
        }
        const buffer2 = new Uint8Array(result.data.buffer);
        const stream = new Uint8ArrayExactReadable(buffer2);
        const packet = AdbPacketHeader.deserialize(stream);
        if (packet.magic !== (packet.command ^ 4294967295)) {
          continue;
        }
        if (packet.payloadLength !== 0) {
          const result2 = await this.#device.raw.transferIn(this.#inEndpoint.endpointNumber, packet.payloadLength);
          packet.payload = new Uint8Array(result2.data.buffer);
        } else {
          packet.payload = EmptyUint8Array;
        }
        return packet;
      }
    } catch (e) {
      if (isErrorName(e, "NetworkError")) {
        await new Promise((resolve) => {
          setTimeout(() => {
            resolve();
          }, 100);
        });
        if (closed) {
          return void 0;
        }
      }
      throw e;
    }
  }
};
var AdbDaemonWebUsbDevice = class _AdbDaemonWebUsbDevice {
  static DeviceBusyError = DeviceBusyError;
  #interface;
  #usbManager;
  #raw;
  get raw() {
    return this.#raw;
  }
  #serial;
  get serial() {
    return this.#serial;
  }
  get name() {
    return this.#raw.productName;
  }
  /**
   * Create a new instance of `AdbDaemonWebUsbConnection` using a specified `USBDevice` instance
   *
   * @param device The `USBDevice` instance obtained elsewhere.
   * @param filters The filters to use when searching for ADB interface. Defaults to {@link ADB_DEFAULT_DEVICE_FILTER}.
   */
  constructor(device, interface_, usbManager) {
    this.#raw = device;
    this.#serial = getSerialNumber(device);
    this.#interface = interface_;
    this.#usbManager = usbManager;
  }
  async #claimInterface() {
    if (!this.#raw.opened) {
      await this.#raw.open();
    }
    const { configuration, interface_, alternate } = this.#interface;
    if (this.#raw.configuration?.configurationValue !== configuration.configurationValue) {
      await this.#raw.selectConfiguration(configuration.configurationValue);
    }
    if (!interface_.claimed) {
      try {
        await this.#raw.claimInterface(interface_.interfaceNumber);
      } catch (e) {
        if (isErrorName(e, "NetworkError")) {
          throw new _AdbDaemonWebUsbDevice.DeviceBusyError(e);
        }
        throw e;
      }
    }
    if (interface_.alternate.alternateSetting !== alternate.alternateSetting) {
      await this.#raw.selectAlternateInterface(interface_.interfaceNumber, alternate.alternateSetting);
    }
    return findUsbEndpoints(alternate.endpoints);
  }
  /**
   * Open the device and create a new connection to the ADB Daemon.
   */
  async connect() {
    const { inEndpoint, outEndpoint } = await this.#claimInterface();
    return new AdbDaemonWebUsbConnection(this, inEndpoint, outEndpoint, this.#usbManager);
  }
};

// node_modules/@yume-chan/adb-daemon-webusb/esm/observer.js
var AdbDaemonWebUsbDeviceObserver = class _AdbDaemonWebUsbDeviceObserver {
  static async create(usb, options = {}) {
    const devices = await usb.getDevices();
    return new _AdbDaemonWebUsbDeviceObserver(usb, devices, options);
  }
  #filters;
  #exclusionFilters;
  #usbManager;
  #onDeviceAdd = new EventEmitter();
  onDeviceAdd = this.#onDeviceAdd.event;
  #onDeviceRemove = new EventEmitter();
  onDeviceRemove = this.#onDeviceRemove.event;
  #onListChange = new StickyEventEmitter();
  onListChange = this.#onListChange.event;
  current = [];
  constructor(usb, initial, options = {}) {
    this.#filters = mergeDefaultAdbInterfaceFilter(options.filters);
    this.#exclusionFilters = options.exclusionFilters;
    this.#usbManager = usb;
    this.current = initial.map((device) => this.#convertDevice(device)).filter((device) => !!device);
    this.#onListChange.fire(this.current);
    this.#usbManager.addEventListener("connect", this.#handleConnect);
    this.#usbManager.addEventListener("disconnect", this.#handleDisconnect);
  }
  #convertDevice(device) {
    const interface_ = matchFilters(device, this.#filters, this.#exclusionFilters);
    if (!interface_) {
      return void 0;
    }
    return new AdbDaemonWebUsbDevice(device, interface_, this.#usbManager);
  }
  #handleConnect = (e) => {
    const device = this.#convertDevice(e.device);
    if (!device) {
      return;
    }
    if (this.current.some((item) => item.raw === device.raw)) {
      return;
    }
    const next = this.current.slice();
    next.push(device);
    this.current = next;
    this.#onDeviceAdd.fire([device]);
    this.#onListChange.fire(this.current);
  };
  #handleDisconnect = (e) => {
    const index = this.current.findIndex((device) => device.raw === e.device);
    if (index !== -1) {
      const device = this.current[index];
      const next = this.current.slice();
      unorderedRemove(next, index);
      this.current = next;
      this.#onDeviceRemove.fire([device]);
      this.#onListChange.fire(this.current);
    }
  };
  stop() {
    this.#usbManager.removeEventListener("connect", this.#handleConnect);
    this.#usbManager.removeEventListener("disconnect", this.#handleDisconnect);
    this.#onDeviceAdd.dispose();
    this.#onDeviceRemove.dispose();
    this.#onListChange.dispose();
  }
};

// node_modules/@yume-chan/adb-daemon-webusb/esm/manager.js
var AdbDaemonWebUsbDeviceManager = class _AdbDaemonWebUsbDeviceManager {
  /**
   * Gets the instance of {@link AdbDaemonWebUsbDeviceManager} using browser WebUSB implementation.
   *
   * May be `undefined` if current runtime does not support WebUSB.
   */
  static BROWSER = /* @__PURE__ */ (() => typeof globalThis.navigator !== "undefined" && globalThis.navigator.usb ? new _AdbDaemonWebUsbDeviceManager(globalThis.navigator.usb) : void 0)();
  #usbManager;
  /**
   * Create a new instance of {@link AdbDaemonWebUsbDeviceManager} using the specified WebUSB implementation.
   * @param usbManager A WebUSB compatible interface.
   */
  constructor(usbManager) {
    this.#usbManager = usbManager;
  }
  /**
   * Call `USB#requestDevice()` to prompt the user to select a device.
   */
  async requestDevice(options = {}) {
    const filters = mergeDefaultAdbInterfaceFilter(options.filters);
    try {
      const device = await this.#usbManager.requestDevice({
        filters,
        exclusionFilters: options.exclusionFilters
      });
      const interface_ = matchFilters(device, filters, options.exclusionFilters);
      if (!interface_) {
        return void 0;
      }
      this.#usbManager.dispatchEvent(new USBConnectionEvent("connect", { device }));
      return new AdbDaemonWebUsbDevice(device, interface_, this.#usbManager);
    } catch (e) {
      if (isErrorName(e, "NotFoundError")) {
        return void 0;
      }
      throw e;
    }
  }
  /**
   * Get all connected and requested devices that match the specified filters.
   */
  async getDevices(options = {}) {
    const filters = mergeDefaultAdbInterfaceFilter(options.filters);
    const devices = await this.#usbManager.getDevices();
    const result = [];
    for (const device of devices) {
      const interface_ = matchFilters(device, filters, options.exclusionFilters);
      if (interface_) {
        result.push(new AdbDaemonWebUsbDevice(device, interface_, this.#usbManager));
      }
    }
    return result;
  }
  trackDevices(options = {}) {
    return AdbDaemonWebUsbDeviceObserver.create(this.#usbManager, options);
  }
};

// node_modules/@yume-chan/adb-credential-web/esm/index.js
function openDatabase() {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open("Tango", 1);
    request.onerror = () => {
      reject(request.error);
    };
    request.onupgradeneeded = () => {
      const db = request.result;
      db.createObjectStore("Authentication", { autoIncrement: true });
    };
    request.onsuccess = () => {
      const db = request.result;
      resolve(db);
    };
  });
}
async function saveKey(key) {
  const db = await openDatabase();
  return new Promise((resolve, reject) => {
    const transaction = db.transaction("Authentication", "readwrite");
    const store = transaction.objectStore("Authentication");
    const putRequest = store.add(key);
    putRequest.onerror = () => {
      reject(putRequest.error);
    };
    putRequest.onsuccess = () => {
      resolve();
    };
    transaction.onerror = () => {
      reject(transaction.error);
    };
    transaction.oncomplete = () => {
      db.close();
    };
  });
}
async function getAllKeys() {
  const db = await openDatabase();
  return new Promise((resolve, reject) => {
    const transaction = db.transaction("Authentication", "readonly");
    const store = transaction.objectStore("Authentication");
    const getRequest = store.getAll();
    getRequest.onerror = () => {
      reject(getRequest.error);
    };
    getRequest.onsuccess = () => {
      resolve(getRequest.result);
    };
    transaction.onerror = () => {
      reject(transaction.error);
    };
    transaction.oncomplete = () => {
      db.close();
    };
  });
}
var AdbWebCredentialStore = class {
  #appName;
  constructor(appName = "Tango") {
    this.#appName = appName;
  }
  /**
   * Generates a RSA private key and store it into LocalStorage.
   *
   * Calling this method multiple times will overwrite the previous key.
   *
   * @returns The private key in PKCS #8 format.
   */
  async generateKey() {
    const { privateKey: cryptoKey } = await crypto.subtle.generateKey({
      name: "RSASSA-PKCS1-v1_5",
      modulusLength: 2048,
      // 65537
      publicExponent: new Uint8Array([1, 0, 1]),
      hash: "SHA-1"
    }, true, ["sign", "verify"]);
    const privateKey = new Uint8Array(await crypto.subtle.exportKey("pkcs8", cryptoKey));
    await saveKey(privateKey);
    return {
      buffer: privateKey,
      name: `${this.#appName}@${globalThis.location.hostname}`
    };
  }
  /**
   * Yields the stored RSA private key.
   *
   * This method returns a generator, so `for await...of...` loop should be used to read the key.
   */
  async *iterateKeys() {
    for (const key of await getAllKeys()) {
      yield {
        buffer: key,
        name: `${this.#appName}@${globalThis.location.hostname}`
      };
    }
  }
};

// probe/src/util.js
function withTimeout(promise, ms, what) {
  let timer;
  const late = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error(`${what} ${ms / 1e3}\uCD08 \uC548\uC5D0 \uC751\uB2F5 \uC5C6\uC74C`)), ms);
  });
  return Promise.race([promise, late]).finally(() => clearTimeout(timer));
}
function explainUsbError(e) {
  const text = `${e?.name ?? ""}: ${e?.message ?? e}`;
  if (/claim interface|Access denied|already in use/i.test(text)) {
    return "\uB2E4\uB978 \uD504\uB85C\uADF8\uB7A8\uC774 \uD0DC\uBE14\uB9BF\uC744 \uC7A1\uACE0 \uC788\uC5B4\uC694. TabletDiag\uB098 adb\uB97C \uB044\uACE0 \uB2E4\uC2DC \uC5F0\uACB0\uD558\uC138\uC694. (" + text + ")";
  }
  return "\uC5F0\uACB0 \uC2E4\uD328: " + text;
}

// probe/src/conn.js
var credentialStore = new AdbWebCredentialStore("tablet-diag-web");
var manager = () => {
  const m = AdbDaemonWebUsbDeviceManager.BROWSER;
  if (!m) throw new Error("\uC774 \uBE0C\uB77C\uC6B0\uC800\uB294 WebUSB\uAC00 \uC548 \uB429\uB2C8\uB2E4. \uD06C\uB86C\uC774\uB098 \uC5E3\uC9C0\uB85C \uC5EC\uC138\uC694.");
  return m;
};
var grantedDevices = () => manager().getDevices();
var pickDevice = () => manager().requestDevice();
async function* splitLines(textStream) {
  let rest = "";
  for await (const chunk of textStream) {
    const parts = (rest + chunk).split(/\r?\n/);
    rest = parts.pop();
    yield* parts;
  }
  if (rest) yield rest;
}
async function openDevice(device) {
  const t0 = performance.now();
  const connection = await withTimeout(device.connect(), 1e4, "USB \uC5F0\uACB0");
  const transport = await withTimeout(
    AdbDaemonTransport.authenticate({ serial: device.serial, connection, credentialStore }),
    3e4,
    "\uC778\uC99D"
  );
  const adb = new Adb(transport);
  const authMs = Math.round(performance.now() - t0);
  const sh = (cmd, ms = 15e3) => withTimeout(adb.subprocess.noneProtocol.spawnWaitText(cmd), ms, cmd);
  const shx = async (cmd, ms = 2e4) => {
    const sp = adb.subprocess.shellProtocol;
    try {
      if (!sp) return { stdout: await sh(cmd, ms), stderr: "", exitCode: 0, timedOut: false };
      const r = await withTimeout(sp.spawnWaitText(cmd), ms, cmd);
      return { stdout: r.stdout, stderr: r.stderr, exitCode: r.exitCode, timedOut: false };
    } catch (e) {
      const msg = String(e?.message ?? e);
      return { stdout: "", stderr: msg, exitCode: -1, timedOut: msg.endsWith("\uC751\uB2F5 \uC5C6\uC74C") };
    }
  };
  const probe = {
    usb: device,
    adb,
    authMs,
    sh,
    shx,
    async stream(cmd) {
      const proc = await adb.subprocess.noneProtocol.spawn(cmd);
      return { lines: splitLines(proc.output.pipeThrough(new TextDecoderStream())), kill: () => proc.kill() };
    },
    async bytes(cmd, ms = 15e3) {
      const proc = await adb.subprocess.noneProtocol.spawn(cmd);
      const chunks = [];
      await withTimeout((async () => {
        for await (const c of proc.output) chunks.push(c);
      })(), ms, cmd);
      const out = new Uint8Array(chunks.reduce((n, c) => n + c.length, 0));
      let at = 0;
      for (const c of chunks) {
        out.set(c, at);
        at += c.length;
      }
      return out;
    },
    async push(path, bytes) {
      const sync = await adb.sync();
      try {
        await sync.write({ filename: path, file: new ReadableStream({ start(c) {
          c.enqueue(bytes);
          c.close();
        } }) });
      } finally {
        await sync.dispose();
      }
    },
    close: () => adb.close()
  };
  probe.serial = (await sh("getprop ro.serialno")).trim();
  probe.model = (await sh("getprop ro.product.model")).trim();
  return probe;
}

// probe/src/tap.js
function isTouchDown(line) {
  if (/\bBTN_TOUCH\s+DOWN\b/.test(line)) return true;
  const m = /\bABS_MT_TRACKING_ID\s+([0-9a-f]{8})\b/i.exec(line);
  return !!m && m[1].toLowerCase() !== "ffffffff";
}

// probe/src/py.js
var PYODIDE = "https://cdn.jsdelivr.net/pyodide/v0.29.3/full/pyodide.mjs";
var ready = null;
window.sleepMs = (ms) => new Promise((r) => setTimeout(r, ms));
async function boot(log2) {
  const t0 = performance.now();
  const { loadPyodide } = await import(
    /* 번들에 안 넣음 */
    PYODIDE
  );
  const py = await loadPyodide();
  if (typeof WebAssembly.Suspending !== "function") {
    log2("\uC8FC\uC758: \uC774 \uD06C\uB86C\uC740 JSPI\uAC00 \uC5C6\uC5B4 \uC9C4\uB2E8 \uCF54\uB4DC\uAC00 \uD0DC\uBE14\uB9BF \uC751\uB2F5\uC744 \uBABB \uAE30\uB2E4\uB9B4 \uC218 \uC788\uC5B4\uC694");
  }
  const files = await (await fetch("py/files.json")).json();
  for (const f of files) {
    const dir = f.split("/").slice(0, -1).join("/");
    if (dir) py.FS.mkdirTree(dir);
    py.FS.writeFile(f, await (await fetch("py/" + f)).text());
  }
  py.runPython("import sys; sys.path.insert(0, '.'); import webdiag");
  log2(`\uD30C\uC774\uC36C \uC900\uBE44 ${Math.round(performance.now() - t0)}ms, \uD30C\uC77C ${files.length}\uAC1C`);
  return py;
}
var pyReady = (log2) => ready ??= boot(log2);
async function listTests(log2) {
  const py = await pyReady(log2);
  return JSON.parse(py.globals.get("webdiag").list_tests());
}
async function runTest(p, id, log2) {
  const py = await pyReady(log2);
  const fn = py.globals.get("webdiag").run_test;
  try {
    return JSON.parse(await fn.callPromising(p, p.serial, id));
  } finally {
    fn.destroy();
  }
}
async function itemTest(p, log2) {
  const py = await pyReady(log2);
  const fn = py.globals.get("webdiag").item_test;
  try {
    return await fn.callPromising(p, p.serial);
  } finally {
    fn.destroy();
  }
}

// probe/src/hand.js
var KEY_LABELS = { KEY_POWER: "\uC804\uC6D0", KEY_VOLUMEUP: "\uBCFC\uB968 +", KEY_VOLUMEDOWN: "\uBCFC\uB968 \u2212" };
function parseInputDevices(raw) {
  let touch = null;
  const keys = /* @__PURE__ */ new Set();
  for (const block of String(raw).split(/^add device \d+:\s*/m).slice(1)) {
    const path = block.split(/\s/)[0];
    const mx = /ABS_MT_POSITION_X\s*:.*?max (\d+)/.exec(block), my = /ABS_MT_POSITION_Y\s*:.*?max (\d+)/.exec(block);
    if (!touch && mx && my) touch = { path, maxX: +mx[1], maxY: +my[1] };
    for (const k of Object.keys(KEY_LABELS)) if (new RegExp(`\\b${k}\\b`).test(block)) keys.add(k);
  }
  return { touch, keys };
}
function touchTracker(dev, cols, rows) {
  let x = null, y = null;
  return (line) => {
    const m = /\b(ABS_MT_POSITION_X|ABS_MT_POSITION_Y)\s+([0-9a-f]{8})\b/i.exec(line);
    if (!m) return null;
    const v = parseInt(m[2], 16);
    if (m[1].endsWith("X")) x = v;
    else y = v;
    if (x === null || y === null) return null;
    const c = Math.min(cols - 1, Math.floor(x / (dev.maxX + 1) * cols));
    const r = Math.min(rows - 1, Math.floor(y / (dev.maxY + 1) * rows));
    return r * cols + c;
  };
}
var keyDown = (line) => /\b(KEY_POWER|KEY_VOLUMEUP|KEY_VOLUMEDOWN)\s+DOWN\b/.exec(line)?.[1] ?? null;
var TOAST_MS = 10500;
var GHOST_PATTERNS = ["\uD770\uC0C9", "\uAC80\uC815", "\uC138\uB85C \uC904\uBB34\uB2AC", "\uAC00\uB85C \uC904\uBB34\uB2AC", "\uCCB4\uD06C\uBB34\uB2AC", "\uCCB4\uD06C\uBB34\uB2AC \uAE5C\uBE61\uC784", "\uD68C\uC0C9", "\uD751\uBC31 \uAE5C\uBE61\uC784"];
var GHOST_STEP_MS = 4e3;
var touchPageHtml = (cols, rows, ghost = "") => `<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no">
<style>html,body{margin:0;height:100%;overflow:hidden;background:#fff;touch-action:none;user-select:none;-webkit-user-select:none;font-family:sans-serif}
#g{position:fixed;inset:0;display:grid;grid-template-columns:repeat(${cols},1fr);grid-template-rows:repeat(${rows},1fr)}
#g i{border:1px solid #c3cad3}#g i.on{background:#34b350;border-color:#2c9a46}
#m{position:fixed;left:0;right:0;top:42%;text-align:center;font-size:6vw;font-weight:700;color:#1757d8;pointer-events:none}
#m small{display:block;margin-top:1vh;font-size:3.6vw;color:#444;font-weight:500}
#b{position:fixed;inset:0}#gm{position:fixed;left:0;right:0;top:3vh;text-align:center;font:700 4vw sans-serif;color:#d22;text-shadow:0 0 6px #fff}
#gm small{display:block;font-size:2.6vw}</style></head>
<body><div id="g"></div><div id="m">\uC7A0\uC2DC\uB9CC\uC694<small>\uACE7 \uC804\uCCB4 \uD654\uBA74\uC774 \uB3FC\uC694</small></div>${ghost ? `<div id="b"></div><div id="gm">${ghost}</div>` : ""}
<script>
const C=${cols},R=${rows},g=document.getElementById("g"),m=document.getElementById("m");
for(let i=0;i<C*R;i++)g.append(document.createElement("i"));
let left=C*R,ready=Infinity,tick=0,ghost=${ghost ? 1 : 0};
const msg=()=>{m.innerHTML=left?"\uB0A8\uC740 \uCE78 "+left:"\uB2E4 \uCC44\uC6E0\uC5B4\uC694<small>PC\uC5D0\uC11C \uD310\uC815\uC744 \uB20C\uB7EC \uC8FC\uC138\uC694</small>"};
function wait(){clearInterval(tick);ready=performance.now()+${TOAST_MS};const f=()=>{const n=Math.ceil((ready-performance.now())/1000);
if(n>0)m.innerHTML="\uC7A0\uC2DC\uB9CC\uC694 "+n+"<small>\uC544\uB798 \uC548\uB0B4\uAC00 \uC0AC\uB77C\uC9C0\uBA74 \uC2DC\uC791\uD574\uC694. \uC190\uB300\uC9C0 \uB9C8\uC138\uC694</small>";else{clearInterval(tick);msg();}};f();tick=setInterval(f,250);}
document.addEventListener("fullscreenchange",()=>{if(ghost)return;if(document.fullscreenElement)wait();else{ready=Infinity;clearInterval(tick);m.innerHTML="\uD654\uBA74\uC744 \uD55C \uBC88 \uB204\uB974\uC138\uC694<small>\uC804\uCCB4 \uD654\uBA74\uC73C\uB85C \uB2E4\uC2DC \uB4E4\uC5B4\uAC00\uC694</small>";}});
function hit(x,y){const c=Math.min(C-1,Math.floor(x/innerWidth*C)),r=Math.min(R-1,Math.floor(y/innerHeight*R)),e=g.children[r*C+c];
if(e&&!e.classList.contains("on")){e.classList.add("on");left--;msg();}}
// \uC190\uAC00\uB77D \uD654\uBA74\uC5D0\uC11C\uB294 \uC190\uC744 \uB5C4 \uB54C(pointerup)\uB9CC \uD06C\uB86C\uC774 \uC804\uCCB4 \uD654\uBA74\uC744 \uD5C8\uB77D\uD55C\uB2E4
addEventListener("pointerup",()=>{if(!document.fullscreenElement)document.documentElement.requestFullscreen({navigationUI:"hide"}).catch(err=>{m.innerHTML="\uC804\uCCB4 \uD654\uBA74 \uC548 \uB428<small>"+err.message+"</small>"});});
function on(e){if(ghost||!document.fullscreenElement||performance.now()<ready)return;
for(const p of (e.getCoalescedEvents?e.getCoalescedEvents():[])||[])hit(p.clientX,p.clientY);hit(e.clientX,e.clientY);}
addEventListener("pointerdown",on);addEventListener("pointermove",e=>{if(e.buttons||e.pointerType==="touch")on(e)});
if(ghost){
// \uACE0\uC2A4\uD2B8 \uD130\uCE58 \uC720\uBC1C \uBB34\uB2AC (\uC0AC\uC6A9\uC790 12/10). \uC561\uC815 \uAD6C\uB3D9 \uC7A1\uC74C\uC774 \uD070 \uBB34\uB2AC\uB97C \uBC88\uAC08\uC544 \uB744\uC6B4\uB2E4.
const P=[["#fff"],["#000"],["repeating-linear-gradient(90deg,#000 0 1px,#fff 1px 2px)"],["repeating-linear-gradient(0deg,#000 0 1px,#fff 1px 2px)"],
["repeating-conic-gradient(#000 0 25%,#fff 0 50%) 0 0/2px 2px"],["repeating-conic-gradient(#000 0 25%,#fff 0 50%) 0 0/2px 2px","repeating-conic-gradient(#fff 0 25%,#000 0 50%) 0 0/2px 2px"],
["#808080"],["#000","#fff"]],b=document.getElementById("b"),t0=performance.now();let f=0;
(function loop(){if(!ghost)return;const p=P[Math.floor((performance.now()-t0)/${GHOST_STEP_MS})%P.length];b.style.background=p[f++%p.length];requestAnimationFrame(loop)})();
const poll=setInterval(()=>fetch("/phase",{cache:"no-store"}).then(r=>r.text()).then(x=>{if(x!=="touch")return;
clearInterval(poll);ghost=0;b.remove();document.getElementById("gm").remove();
if(document.fullscreenElement){ready=0;msg();}else m.innerHTML="\uD654\uBA74\uC744 \uD55C \uBC88 \uB204\uB974\uC138\uC694<small>\uC804\uCCB4 \uD654\uBA74\uC73C\uB85C \uB2E4\uC2DC \uB4E4\uC5B4\uAC00\uC694</small>";}).catch(()=>{}),1000);
}
<\/script></body></html>`;

// probe/src/diag.js
var $ = (id) => document.getElementById(id);
var esc = (s) => String(s ?? "").replace(/\s*[—·]\s*/g, ", ").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
var log = (t) => console.log("[diag] " + t);
var ICON = {
  "basic.info": '<rect x="8" y="3" width="16" height="26" rx="2"/><path d="M14 25h4"/><path d="M16 14v6M16 10v.5"/>',
  "basic.access": '<path d="M16 3l10 4v8c0 7-4.5 11-10 14-5.5-3-10-7-10-14V7z"/><path d="M11.5 16l3 3 6-6"/>',
  "display.info": '<rect x="3" y="6" width="26" height="17" rx="2"/><path d="M12 28h8M16 23v5"/>',
  "media.camera": '<path d="M4 10h6l2-3h8l2 3h6v15H4z"/><circle cx="16" cy="17" r="5"/>',
  "media.audio": '<rect x="12" y="3" width="8" height="15" rx="4"/><path d="M7 15a9 9 0 0018 0M16 24v5M11 29h10"/>',
  "sensor.list": '<circle cx="16" cy="16" r="3"/><path d="M9.5 9.5a9 9 0 000 13M22.5 9.5a9 9 0 010 13M5.5 5.5a15 15 0 000 21M26.5 5.5a15 15 0 010 21"/>',
  "sensor.input": '<path d="M12 16V7a2 2 0 014 0v8"/><path d="M16 14v-2a2 2 0 014 0v3M20 14a2 2 0 014 0v5c0 5-3 9-8 9h-1c-3 0-5-1-7-4l-3-5a2 2 0 013-2.5l3 3.5"/>',
  "power.battery": '<rect x="4" y="9" width="22" height="14" rx="2"/><path d="M26 13h2v6h-2"/><path d="M15 12l-3 5h5l-3 5"/>',
  "power.usb": '<path d="M16 3v20"/><path d="M12 7l4-4 4 4"/><path d="M16 17l-6-4v-3M16 14l6-3V8"/><circle cx="16" cy="26" r="3"/><rect x="8" y="8" width="4" height="2"/><circle cx="22" cy="7" r="1.5"/>',
  "power.thermal": '<path d="M13 5a3 3 0 016 0v13a6 6 0 11-6 0z"/><path d="M16 12v10"/><circle cx="16" cy="23" r="2"/>',
  "radio.wifi": '<path d="M3 12a19 19 0 0126 0M7 16a13 13 0 0118 0M11 20a7 7 0 0110 0"/><circle cx="16" cy="25" r="1.6"/>',
  "radio.bluetooth": '<path d="M10 10l12 12-6 6V4l6 6-12 12"/>',
  "radio.gps": '<path d="M16 29s9-8.5 9-16a9 9 0 00-18 0c0 7.5 9 16 9 16z"/><circle cx="16" cy="13" r="3.5"/>',
  "system.kernel": '<rect x="8" y="8" width="16" height="16" rx="2"/><rect x="12" y="12" width="8" height="8"/><path d="M12 4v4M20 4v4M12 24v4M20 24v4M4 12h4M4 20h4M24 12h4M24 20h4"/>',
  "sensor.motion": '<rect x="10" y="6" width="12" height="20" rx="2"/><path d="M5 12a12 12 0 013-6M27 20a12 12 0 01-3 6"/><path d="M5 7v5h5M27 25v-5h-5"/>',
  "hand.ghost": '<rect x="7" y="3" width="18" height="26" rx="2"/><path d="M12 13c0-3 8-3 8 0v7l-1.5-1.5L17 20l-1-1.5-1 1.5-1.5-1.5L12 20z"/><path d="M14.5 14h.01M17.5 14h.01"/>',
  "hand.touch": '<rect x="7" y="3" width="18" height="26" rx="2"/><path d="M11 8h10M11 13h10M11 18h10M14 8v15M18 8v15"/>',
  "hand.keys": '<rect x="9" y="3" width="14" height="26" rx="2"/><path d="M25 8v4M25 15v4M7 10v6"/>',
  "media.speaker": '<path d="M5 12h5l7-6v20l-7-6H5z"/><path d="M21 11a6 6 0 010 10M24.5 7.5a11 11 0 010 17"/>'
};
var icon = (id) => `<svg viewBox="0 0 32 32" aria-hidden="true">${Object.hasOwn(ICON, id) && ICON[id] || '<circle cx="16" cy="16" r="10"/>'}</svg>`;
var tileState = (r) => !r ? "wait" : r.running ? "run" : { PASS: "pass", INFO: "skip", SKIP: "skip", WARN: "warn" }[r.status] ?? "fail";
var BADGE = { pass: "\u2713", fail: "\u2717", warn: "?", skip: "", run: "", wait: "" };
var STATUS_KO = { PASS: "\uD1B5\uACFC", FAIL: "\uBD88\uD569\uACA9", WARN: "\uD655\uC778 \uD544\uC694", INFO: "\uCC38\uACE0", SKIP: "\uAC80\uC0AC \uBABB \uD568", ERROR: "\uC624\uB958" };
var chipState = (s) => ({ PASS: "pass", FAIL: "fail", ERROR: "fail", WARN: "warn", INFO: "info" })[s] ?? "skip";
var powerType = (sn) => sn.startsWith("TN") ? "T2N, \uB17C\uBC30\uD130\uB9AC" : sn.endsWith("N") ? "S2N/S2PRON, \uB17C\uBC30\uD130\uB9AC" : "S2/S2PRO, \uBC30\uD130\uB9AC";
var TESTS = [];
var HAND = [
  { id: "hand.ghost", name: "\uACE0\uC2A4\uD2B8 \uD130\uCE58", description: "\uC190\uC744 \uB5C0 \uCC44 1\uBD84 \uB3D9\uC548 \uC7A1\uC74C\uC774 \uD070 \uD654\uBA74 \uBB34\uB2AC(\uCD5C\uB300 \uBC1D\uAE30), \uC640\uC774\uD30C\uC774 \uAC80\uC0C9, CPU \uBD80\uD558\uB97C \uAC78\uACE0 \uC800\uC808\uB85C \uD130\uCE58\uAC00 \uB4E4\uC5B4\uC624\uB294\uC9C0 \uBD05\uB2C8\uB2E4. \uD55C \uBC88\uC774\uB77C\uB3C4 \uB4E4\uC5B4\uC624\uBA74 \uBD88\uD569\uACA9\uC785\uB2C8\uB2E4." },
  { id: "hand.touch", name: "\uD130\uCE58 \uCE78 \uCC44\uC6B0\uAE30", description: "\uD0DC\uBE14\uB9BF\uC5D0 \uCE78\uC744 \uB744\uC6B0\uACE0 \uC190\uAC00\uB77D\uC73C\uB85C \uD654\uBA74 \uC804\uCCB4\uB97C \uBB38\uC9C8\uB7EC \uC548 \uB20C\uB9AC\uB294 \uACF3\uC774 \uC5C6\uB294\uC9C0 \uBD05\uB2C8\uB2E4. \uB2E4 \uCC44\uC6B4 \uB4A4 \uC5D4\uC9C0\uB2C8\uC5B4\uAC00 \uC815\uC0C1\uC778\uC9C0 \uB204\uB985\uB2C8\uB2E4." },
  { id: "hand.keys", name: "\uBC84\uD2BC (\uC804\uC6D0, \uBCFC\uB968)", description: "\uC804\uC6D0, \uBCFC\uB968 +, \uBCFC\uB968 \u2212 \uB97C \uD558\uB098\uC529 \uB20C\uB7EC \uC785\uB825\uC774 \uB4E4\uC5B4\uC624\uB294\uC9C0 \uBCF4\uACE0, \uD0A4\uAC10\uC774 \uC774\uC0C1\uD558\uC9C0 \uC54A\uC740\uC9C0 \uC5D4\uC9C0\uB2C8\uC5B4\uAC00 \uD310\uC815\uD569\uB2C8\uB2E4." }
];
var TOUCH_COLS = 8;
var TOUCH_ROWS = 12;
var tabs = /* @__PURE__ */ new Map();
var current = null;
function verdictOf(t) {
  if (t.running) return "run";
  const st = testsOf(t).map((x) => tileState(t.results.get(x.id)));
  if (!t.finished) return t.gone ? "gone" : "idle";
  if (st.includes("fail")) return "fail";
  return st.includes("warn") ? "warn" : "pass";
}
var DIAG_API = "https://tablet-diag-api.tori-50b.workers.dev";
var apiBase = () => location.hostname === "127.0.0.1" && localStorage.getItem("diag_api") || DIAG_API;
var diagKey = () => localStorage.getItem("diag_key") || "";
var testsOf = (t) => t.tests ?? TESTS;
async function api(path, opt = {}) {
  if (!apiBase()) throw new Error("\uC11C\uBC84 \uC8FC\uC18C\uAC00 \uC5C6\uC5B4\uC694");
  if (!diagKey()) throw new Error("\uC9C4\uB2E8 \uD0A4\uAC00 \uC5C6\uC5B4\uC694. \uAE30\uB85D \uBCF4\uAE30\uC5D0\uC11C \uB123\uC5B4 \uC8FC\uC138\uC694");
  const r = await fetch(apiBase() + path, { ...opt, headers: { Authorization: "Bearer " + diagKey(), "Content-Type": "application/json" } });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || "\uC11C\uBC84 " + r.status);
  return j;
}
var saveChain = Promise.resolve();
function saveRun(t) {
  if (t.view || !t.runId) return;
  const body = JSON.stringify({
    serial: t.p.serial,
    housing: t.housing,
    model: t.p.model,
    engineer: engineer(),
    startedAt: t.startedAt.toISOString(),
    verdict: t.gone && !t.finished ? "stopped" : verdictOf(t),
    tests: TESTS.map(({ id, name, description }) => ({ id, name, description })),
    results: [...t.results].filter(([, r]) => !r.running),
    reruns: t.reruns ?? []
  });
  saveChain = saveChain.then(() => api(`/runs/${t.runId}`, { method: "PUT", body })).then(() => {
    t.saved = "\uAE30\uB85D \uC800\uC7A5\uB428 " + (/* @__PURE__ */ new Date()).toLocaleTimeString("ko-KR");
  }, (e) => {
    t.saved = "\uAE30\uB85D \uC800\uC7A5 \uC548 \uB428: " + e.message;
  }).then(() => {
    if (current === t && !t.ask) render();
  });
}
function engineer() {
  try {
    return JSON.parse(localStorage.getItem("fa_pass") || "{}").n || "";
  } catch {
    return "";
  }
}
var TABLET_SVG = `<svg viewBox="0 0 62 44" aria-hidden="true"><defs><linearGradient id="wp" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#7fb4e8"/><stop offset=".55" stop-color="#2d6cc0"/><stop offset="1" stop-color="#173f80"/></linearGradient></defs>
  <rect x="1" y="1" width="60" height="42" rx="4" fill="#2b2b2e"/><rect x="4" y="4" width="54" height="36" rx="1.5" fill="url(#wp)"/><path d="M4 30c10-8 20 4 30-4s16-2 24-6v20H4z" fill="#ffffff" opacity=".25"/></svg>`;
var badRows = (r) => (r?.findings ?? []).filter((f) => ["FAIL", "ERROR", "WARN"].includes(f.status));
var why = (r, s) => s === "fail" || s === "warn" ? badRows(r)[0]?.label ?? STATUS_KO[r.status] : s === "skip" ? STATUS_KO[r.status] : "";
function render() {
  $("who").textContent = engineer() ? `\uC5D4\uC9C0\uB2C8\uC5B4 ${engineer()}` : "";
  renderConnect();
  renderHist();
  $("tabs").innerHTML = [...tabs.values()].map((t2, i) => {
    const v2 = verdictOf(t2), n = problems(t2).length;
    const s = { run: "\uC9C4\uB2E8 \uC911", pass: "\uD1B5\uACFC", fail: `\uBD88\uD569\uACA9 ${n}\uAC74`, warn: `\uD655\uC778 \uD544\uC694 ${n}\uAC74`, gone: "\uC5F0\uACB0 \uB04A\uAE40", idle: "\uC9C4\uB2E8 \uC804" }[v2];
    return `<button class="tab ${t2 === current ? "on" : ""}" data-i="${i}" data-s="${v2}" title="${s}"><span class="sq"></span>
      <span><b>${esc(t2.p.model)}</b><br><span class="sn">${esc(t2.p.serial)}  ${t2.view ? "\uAE30\uB85D " + t2.startedAt.toLocaleDateString("ko-KR") : s}${t2.mismatch ? ", \uC77C\uB828\uBC88\uD638 \uB2E4\uB984" : ""}</span></span></button>`;
  }).join("");
  [...$("tabs").children].forEach((b) => b.onclick = () => {
    current = [...tabs.values()][+b.dataset.i];
    render();
  });
  $("main").querySelector(".sheet")?.remove();
  if (!current) return;
  const t = current, v = verdictOf(t), bad = problems(t);
  const done = testsOf(t).filter((x) => t.results.get(x.id) && !t.results.get(x.id).running).length;
  const title = {
    run: `\uC9C4\uB2E8 \uC911 ${done}/${testsOf(t).length}`,
    pass: "\uBB38\uC81C \uC5C6\uC74C",
    fail: `\uBC1C\uACAC\uB41C \uBB38\uC81C ${bad.length}\uAC74`,
    warn: `\uBC1C\uACAC\uB41C \uBB38\uC81C ${bad.length}\uAC74`,
    gone: t.view ? "\uB05D\uAE4C\uC9C0 \uBABB \uD55C \uC9C4\uB2E8" : "\uCF00\uC774\uBE14\uC774 \uBE60\uC84C\uC5B4\uC694",
    idle: "\uC9C4\uB2E8 \uC804"
  }[v];
  const sheet = document.createElement("section");
  sheet.className = "sheet";
  sheet.innerHTML = `
    <div class="head">
      <div class="dev">${TABLET_SVG}<div><b>${esc(t.p.model)}</b><span>${esc(powerType(t.p.serial))}</span><span>\uC2DC\uC2A4\uD15C ${esc(t.p.serial)}</span><span>\uAC01\uC778 ${esc(t.housing)}</span></div></div>
      <span class="sp"></span>
      <div class="ttl"><h2>${title}</h2>
        <div class="s1">${t.view ? "\uC9C4\uB2E8 \uAE30\uB85D" : "\uD0DC\uBE14\uB9BF \uB9AC\uC18C\uC2A4 \uAC80\uC0AC\uAE30"}${(t.view ? t.engineer : engineer()) ? ", \uC5D4\uC9C0\uB2C8\uC5B4 " + esc(t.view ? t.engineer : engineer()) : ""}</div>
        <div class="s2">${t.startedAt ? t.startedAt.toLocaleString("ko-KR") : ""}</div>
        <div class="acts">${t.running ? `<div class="bar"><i style="width:${Math.round(done / testsOf(t).length * 100)}%"></i></div>` : ""}
          ${t.view ? `<button class="btn" id="vclose">\uAE30\uB85D \uB2EB\uAE30</button>` : `<button class="btn" id="go" ${t.running || t.gone ? "disabled" : ""}>${t.finished ? "\uB2E4\uC2DC \uC9C4\uB2E8" : "\uC9C4\uB2E8 \uC2DC\uC791"}</button>`}</div>
        <div class="note">${esc(t.note ?? "")}</div><div class="note">${esc(t.saved ?? "")}</div></div>
    </div>
    ${t.mismatch ? `<p class="mm">${esc(mismatchText(t))}</p>` : ""}
    ${t.ask ? `<div class="ask">${askHtml(t)}</div>` : ""}
    <div class="grid">${testsOf(t).map((x) => {
    const r = t.results.get(x.id), s = tileState(r);
    return `<button class="tile ${t.open === x.id ? "open" : ""}" data-id="${esc(x.id)}" data-s="${s}" title="${esc(x.description)}">
        <span class="box"><span class="badge">${BADGE[s]}</span>${icon(x.id)}</span><span class="nm">${esc(x.name)}</span>
        ${r && !r.running && why(r, s) ? `<span class="why">${esc(why(r, s))}</span>` : ""}</button>`;
  }).join("")}</div>`;
  $("main").append(sheet);
  if (t.view) sheet.querySelector("#vclose").onclick = () => closeView(t);
  else sheet.querySelector("#go").onclick = () => diagnose(t);
  sheet.querySelectorAll(".tile").forEach((b) => b.onclick = () => toggleDetail(t, b.dataset.id));
  if (t.ask) bindAsk(t);
  if (t.open) {
    placeDetail(t, !!t.slide);
    t.slide = false;
  }
}
function ask(t, a) {
  return new Promise((done) => {
    t.ask = { ...a, done: (v) => {
      t.ask = null;
      done(v);
      render();
    } };
    render();
    $("main").querySelector(".ask")?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  });
}
function askHtml(t) {
  const a = t.ask;
  return `<div class="ah"><b>\uC190 \uAC80\uC0AC</b><span>${esc(a.title)}</span></div><p>${esc(a.text)}</p>${a.body?.() ?? ""}
    ${a.auto ? `<div class="ab"><span class="note">${esc(a.wait?.() ?? "")}</span></div>` : `<div class="ab"><button class="btn ok" ${a.ready?.() === false ? "disabled" : ""}>\uC815\uC0C1</button><button class="btn bad">\uC774\uC0C1 \uC788\uC74C</button>
    ${a.ready?.() === false ? `<span class="note">${esc(a.wait?.() ?? "")}</span>` : ""}
    ${a.ready === void 0 && a.wait ? `<span class="note">${esc(a.wait())}</span>` : ""}</div>`}`;
}
function bindAsk(t) {
  const el = $("main").querySelector(".ask");
  if (!el || t.ask.auto) return;
  el.querySelector(".ok").onclick = () => t.ask?.done(true);
  el.querySelector(".bad").onclick = () => t.ask?.done(false);
}
function refreshAsk(t) {
  if (t.askFrame || t !== current) return;
  t.askFrame = requestAnimationFrame(() => {
    t.askFrame = 0;
    const el = $("main").querySelector(".ask");
    if (el && t.ask) {
      el.innerHTML = askHtml(t);
      bindAsk(t);
    }
  });
}
var handResult = (id, ok, sec, findings, summary, advice = "") => ({
  id,
  status: ok === true ? "PASS" : ok === false ? "FAIL" : "WARN",
  pass: ok === true,
  sec,
  findings,
  summary,
  advice
});
var judged = (ok) => ({ label: "\uC5D4\uC9C0\uB2C8\uC5B4 \uD310\uC815", value: ok ? "\uC815\uC0C1" : "\uC774\uC0C1 \uC788\uC74C", status: ok ? "PASS" : "FAIL", note: "" });
async function muteTouchSound(p) {
  const was = (await p.sh("settings get system sound_effects_enabled")).trim();
  await p.sh("settings put system sound_effects_enabled 0");
  return () => p.sh(`settings put system sound_effects_enabled ${was === "0" ? 0 : 1}`).catch(() => {
  });
}
var gridOf = (touch) => touch.maxX <= touch.maxY ? [TOUCH_COLS, TOUCH_ROWS] : [TOUCH_ROWS, TOUCH_COLS];
async function closeChrome(p, page) {
  await page.stop();
  await p.sh("am force-stop com.android.chrome");
}
async function touchTest(t) {
  const p = t.p, t0 = Date.now();
  const kept = t.handPage;
  t.handPage = null;
  const { touch } = parseInputDevices(await p.sh("getevent -pl", 25e3));
  if (!touch && kept && !t.gone) await closeChrome(p, kept.page);
  if (!touch) return handResult(
    "hand.touch",
    false,
    0,
    [{ label: "\uD130\uCE58 \uC7A5\uCE58", value: "\uC778\uC2DD \uC548 \uB428", status: "FAIL", note: "" }],
    "\uD130\uCE58 \uC7A5\uCE58\uB97C \uCC3E\uC9C0 \uBABB\uD588\uC5B4\uC694",
    "\uD130\uCE58 FPC \uCEE4\uB125\uD130 \uC7AC\uCCB4\uACB0, \uD130\uCE58 IC \uC804\uC6D0\uACFC I2C \uB77C\uC778\uC744 \uC810\uAC80\uD558\uC138\uC694."
  );
  const [cols, rows] = gridOf(touch);
  const hit = /* @__PURE__ */ new Set(), track = touchTracker(touch, cols, rows), all = cols * rows;
  const unmute = await muteTouchSound(p);
  let page, readyAt;
  if (kept) {
    page = kept.page;
    kept.touchNow();
    readyAt = Date.now();
  } else {
    page = await serveToTablet(p, touchPageHtml(cols, rows));
    await openChrome(p, page.url);
    await new Promise((r) => setTimeout(r, 1500));
    await p.sh("input tap 600 960");
    readyAt = Date.now() + TOAST_MS - 300;
  }
  const tickPc = setInterval(() => {
    refreshAsk(t);
    if (Date.now() >= readyAt) clearInterval(tickPc);
  }, 500);
  const s = await p.stream(`getevent -lt ${touch.path}`);
  const pump = (async () => {
    try {
      for await (const line of s.lines) {
        const c = track(line);
        if (c !== null && Date.now() >= readyAt && !hit.has(c)) {
          hit.add(c);
          refreshAsk(t);
        }
      }
    } catch {
    }
  })();
  const ok = await ask(t, {
    title: "\uD130\uCE58 \uCE78 \uCC44\uC6B0\uAE30",
    text: "\uD0DC\uBE14\uB9BF \uD654\uBA74\uC758 \uBAA8\uB4E0 \uCE78\uC744 \uBB38\uC9C0\uB974\uC138\uC694. \uB204\uB978 \uCE78\uC740 \uD0DC\uBE14\uB9BF\uACFC \uC544\uB798 PC \uCE78\uC5D0 \uAC19\uC774 \uCD08\uB85D\uC73C\uB85C \uCE60\uD574\uC838\uC694. \uB04A\uAE40\uC774\uB098 \uD290\uC774 \uC5C6\uC5C8\uC73C\uBA74 \uC815\uC0C1\uC744 \uB204\uB974\uC138\uC694. \uB2E4 \uC548 \uCC44\uC6CC\uB3C4 \uC815\uC0C1\uC744 \uB204\uB97C \uC218 \uC788\uC5B4\uC694.",
    wait: () => Date.now() < readyAt ? `\uD0DC\uBE14\uB9BF \uC900\uBE44 \uC911 ${Math.ceil((readyAt - Date.now()) / 1e3)}\uCD08` : `${hit.size}/${all}\uCE78 \uCC44\uC6C0`,
    // 다 안 채워도 엔지니어가 합격을 누를 수 있다 (사용자 12/10)
    body: () => `<div class="tg" style="grid-template-columns:repeat(${cols},1fr)">${Array.from({ length: all }, (_, i) => `<i class="${hit.has(i) ? "on" : ""}"></i>`).join("")}</div>`
  });
  clearInterval(tickPc);
  s.kill();
  await pump;
  if (!t.gone) {
    await closeChrome(p, page);
    await p.sh("input keyevent KEYCODE_HOME");
    await unmute();
  }
  if (ok === null) return null;
  const miss = all - hit.size;
  return handResult(
    "hand.touch",
    ok,
    Math.round((Date.now() - t0) / 1e3),
    [
      {
        label: "\uCC44\uC6B4 \uCE78",
        value: `${hit.size} / ${all}`,
        status: !miss ? "PASS" : ok ? "INFO" : "FAIL",
        note: !miss ? "" : ok ? `${miss}\uCE78\uC744 \uC548 \uCC44\uC6B0\uACE0 \uC5D4\uC9C0\uB2C8\uC5B4\uAC00 \uD569\uACA9 \uCC98\uB9AC` : `${miss}\uCE78\uC774 \uC548 \uB20C\uB838\uC5B4\uC694`
      },
      judged(ok)
    ],
    ok ? "\uD130\uCE58 \uC815\uC0C1 (\uC5D4\uC9C0\uB2C8\uC5B4 \uD310\uC815)" : `\uD130\uCE58 \uC774\uC0C1 (\uC5D4\uC9C0\uB2C8\uC5B4 \uD310\uC815${miss ? `, \uC548 \uB20C\uB9B0 \uCE78 ${miss}\uAC1C` : ""})`,
    ok ? "" : "\uC548 \uB20C\uB9AC\uB294 \uC790\uB9AC\uAC00 \uC788\uC73C\uBA74 \uD130\uCE58 \uD328\uB110 \uBD88\uB7C9 \uB610\uB294 FPC \uC811\uCD09 \uBD88\uB7C9\uC785\uB2C8\uB2E4."
  );
}
async function ghostTest(t, ms = 6e4, keep = false) {
  const p = t.p, t0 = Date.now();
  const { touch } = parseInputDevices(await p.sh("getevent -pl", 25e3));
  if (!touch) return handResult("hand.ghost", null, 0, [{ label: "\uD130\uCE58 \uC7A5\uCE58", value: "\uC778\uC2DD \uC548 \uB428", status: "WARN", note: "" }], "\uD130\uCE58 \uC7A5\uCE58\uAC00 \uC5C6\uC5B4 \uACE0\uC2A4\uD2B8 \uD130\uCE58\uB97C \uBABB \uBD24\uC5B4\uC694");
  const bright = (await p.sh("settings get system screen_brightness")).trim(), mode = (await p.sh("settings get system screen_brightness_mode")).trim();
  await p.sh("settings put system screen_brightness_mode 0; settings put system screen_brightness 255");
  const [cols, rows] = gridOf(touch);
  let phase = "ghost";
  const page = await serveToTablet(p, (path) => path.startsWith("/phase") ? phase : touchPageHtml(cols, rows, keep ? "\uC190\uB300\uC9C0 \uB9C8\uC138\uC694<small>\uB05D\uB098\uBA74 \uBC14\uB85C \uCE78 \uCC44\uC6B0\uAE30\uAC00 \uB098\uC640\uC694</small>" : "\uC190\uB300\uC9C0 \uB9C8\uC138\uC694"));
  await openChrome(p, page.url);
  await new Promise((r) => setTimeout(r, 1500));
  await p.sh("input tap 600 960");
  const start = Date.now(), track = touchTracker(touch, 4, 6), ghosts = [];
  await p.sh(`for i in 1 2 3 4; do timeout ${Math.ceil(ms / 1e3) + 2} sh -c 'while :; do :; done' >/dev/null 2>&1 & done`).catch(() => {
  });
  const s = await p.stream(`getevent -lt ${touch.path}`);
  let last = -1;
  const pump = (async () => {
    try {
      for await (const line of s.lines) {
        const cell = track(line);
        if (!isTouchDown(line)) continue;
        const sec = (Date.now() - start) / 1e3;
        if (sec - last < 0.3) continue;
        last = sec;
        ghosts.push({ sec, cell, pat: GHOST_PATTERNS[Math.floor(sec * 1e3 / GHOST_STEP_MS) % GHOST_PATTERNS.length] });
        refreshAsk(t);
      }
    } catch {
    }
  })();
  const scan = setInterval(() => p.sh("cmd wifi start-scan").catch(() => {
  }), 1e4);
  const tick = setInterval(() => refreshAsk(t), 1e3);
  const ok = await Promise.race([
    ask(t, {
      title: "\uACE0\uC2A4\uD2B8 \uD130\uCE58",
      auto: true,
      text: "\uD0DC\uBE14\uB9BF\uC5D0\uC11C \uC190\uC744 \uB5BC \uC8FC\uC138\uC694. 1\uBD84 \uB3D9\uC548 \uD654\uBA74 \uBB34\uB2AC, \uC640\uC774\uD30C\uC774, CPU \uBD80\uD558\uB97C \uAC78\uACE0 \uC800\uC808\uB85C \uD130\uCE58\uAC00 \uB4E4\uC5B4\uC624\uB294\uC9C0 \uBD10\uC694. \uB204\uB97C \uAC83\uC740 \uC5C6\uC5B4\uC694.",
      wait: () => `\uB0A8\uC740 \uC2DC\uAC04 ${Math.max(0, Math.ceil((ms - (Date.now() - start)) / 1e3))}\uCD08, \uC800\uC808\uB85C \uB4E4\uC5B4\uC628 \uD130\uCE58 ${ghosts.length}\uBC88`
    }),
    new Promise((r) => setTimeout(() => r(true), ms))
  ]);
  if (t.ask?.auto) t.ask.done(true);
  clearInterval(scan);
  clearInterval(tick);
  s.kill();
  await pump;
  if (!t.gone) {
    await p.sh(`settings put system screen_brightness_mode ${mode === "1" ? 1 : 0}; settings put system screen_brightness ${/^\d+$/.test(bright) ? bright : 128}`);
    if (keep && ok !== null) t.handPage = { page, touchNow: () => {
      phase = "touch";
    } };
    else await closeChrome(p, page);
  }
  if (ok === null || t.gone) return null;
  const where = (g) => g.cell === null ? "" : `, ${Math.floor(g.cell / 4) + 1}\uD589 ${g.cell % 4 + 1}\uC5F4`;
  return handResult(
    "hand.ghost",
    !ghosts.length,
    Math.round((Date.now() - t0) / 1e3),
    [
      { label: "\uC800\uC808\uB85C \uB4E4\uC5B4\uC628 \uD130\uCE58", value: `${ghosts.length}\uBC88`, status: ghosts.length ? "FAIL" : "PASS", note: "1\uBD84, \uC190 \uB5C0 \uC0C1\uD0DC" },
      ...ghosts.slice(0, 8).map((g, i) => ({ label: `${i + 1}\uBC88\uC9F8`, value: `${g.sec.toFixed(1)}\uCD08${where(g)}`, status: "FAIL", note: `\uD654\uBA74 \uBB34\uB2AC: ${g.pat}` })),
      { label: "\uAC74 \uC7A1\uC74C", value: "\uD654\uBA74 \uBB34\uB2AC 8\uC885(\uCD5C\uB300 \uBC1D\uAE30), \uC640\uC774\uD30C\uC774 \uAC80\uC0C9, CPU 4\uAC1C \uBD80\uD558", status: "INFO", note: "\uCDA9\uC804\uAE30 \uC7A1\uC74C\uC740 PC \uCF00\uC774\uBE14\uB9CC. \uC2E4\uC81C \uCDA9\uC804\uAE30\uB294 \uB530\uB85C \uAF42\uACE0 \uB2E4\uC2DC \uB3CC\uB9AC\uC138\uC694" }
    ],
    ghosts.length ? `\uACE0\uC2A4\uD2B8 \uD130\uCE58 ${ghosts.length}\uBC88 \uB4E4\uC5B4\uC634` : "\uACE0\uC2A4\uD2B8 \uD130\uCE58 \uC5C6\uC74C (1\uBD84)",
    ghosts.length ? "\uD2B9\uC815 \uBB34\uB2AC\uC5D0\uC11C\uB9CC \uB098\uBA74 \uC561\uC815 \uAD6C\uB3D9 \uC7A1\uC74C(LCD\uC640 \uD130\uCE58 FPC \uAC04\uC12D, \uC811\uC9C0), \uBB34\uB2AC\uC640 \uC0C1\uAD00\uC5C6\uC73C\uBA74 \uD130\uCE58 IC \uC804\uC6D0\uC774\uB098 \uCDA9\uC804 \uC7A1\uC74C\uC744 \uC758\uC2EC\uD558\uC138\uC694." : ""
  );
}
async function keyTest(t) {
  const p = t.p, t0 = Date.now();
  const have = [...parseInputDevices(await p.sh("getevent -pl", 25e3)).keys];
  if (!have.length) return handResult(
    "hand.keys",
    null,
    0,
    [{ label: "\uBC84\uD2BC \uC7A5\uCE58", value: "\uC778\uC2DD \uC548 \uB428", status: "WARN", note: "" }],
    "\uBC84\uD2BC \uC785\uB825 \uC7A5\uCE58\uB97C \uCC3E\uC9C0 \uBABB\uD588\uC5B4\uC694",
    "\uBC84\uD2BC FPC \uCEE4\uB125\uD130\uC640 GPIO \uB77C\uC778\uC744 \uC810\uAC80\uD558\uC138\uC694."
  );
  const got = /* @__PURE__ */ new Map(), s = await p.stream("getevent -lt");
  const pump = (async () => {
    try {
      for await (const line of s.lines) {
        const k = keyDown(line);
        if (k) {
          got.set(k, (got.get(k) ?? 0) + 1);
          refreshAsk(t);
        }
      }
    } catch {
    }
  })();
  const ok = await ask(t, {
    title: "\uBC84\uD2BC (\uC804\uC6D0, \uBCFC\uB968)",
    text: "\uD0DC\uBE14\uB9BF\uC758 \uBC84\uD2BC\uC744 \uD558\uB098\uC529 \uB20C\uB7EC \uBCF4\uC138\uC694. \uB2E4 \uB4E4\uC5B4\uC624\uBA74 \uB204\uB974\uB294 \uB290\uB08C(\uD5D0\uAC70\uC6C0, \uAC78\uB9BC, \uC548 \uD280\uC5B4\uB098\uC634)\uAE4C\uC9C0 \uBCF4\uACE0 \uD310\uC815\uD558\uC138\uC694.",
    ready: () => have.every((k) => got.has(k)),
    wait: () => "\uC544\uC9C1 \uC548 \uB20C\uB9B0 \uBC84\uD2BC\uC774 \uC788\uC5B4\uC694",
    body: () => `<div class="kb">${have.map((k) => `<span class="${got.has(k) ? "on" : ""}"><b>${KEY_LABELS[k]}</b>${got.has(k) ? `\uB4E4\uC5B4\uC634 ${got.get(k)}\uBC88` : "\uB20C\uB7EC \uC8FC\uC138\uC694"}</span>`).join("")}</div>`
  });
  s.kill();
  await pump;
  if (!t.gone) await p.sh("input keyevent KEYCODE_WAKEUP");
  if (ok === null) return null;
  const missing = have.filter((k) => !got.has(k));
  return handResult("hand.keys", ok && !missing.length, Math.round((Date.now() - t0) / 1e3), [
    ...have.map((k) => ({ label: KEY_LABELS[k], value: got.has(k) ? `${got.get(k)}\uBC88 \uB4E4\uC5B4\uC634` : "\uC548 \uB4E4\uC5B4\uC634", status: got.has(k) ? "PASS" : "FAIL", note: "" })),
    judged(ok)
  ], ok ? "\uBC84\uD2BC \uC815\uC0C1 (\uC5D4\uC9C0\uB2C8\uC5B4 \uD310\uC815)" : "\uBC84\uD2BC \uC774\uC0C1 (\uC5D4\uC9C0\uB2C8\uC5B4 \uD310\uC815)", ok ? "" : "\uC785\uB825\uC774 \uC548 \uB4E4\uC5B4\uC624\uBA74 \uBC84\uD2BC FPC, \uD0A4\uAC10 \uC774\uC0C1\uC774\uBA74 \uBC84\uD2BC \uBD80\uD488\uC774\uB098 \uCF00\uC774\uC2A4 \uC870\uB9BD\uC744 \uD655\uC778\uD558\uC138\uC694.");
}
async function speakerAsk(t, r) {
  if (r.status !== "INFO") return r;
  const ok = await ask(t, {
    title: "\uC2A4\uD53C\uCEE4 \uC18C\uB9AC",
    text: "\uBC29\uAE08 \uD0DC\uBE14\uB9BF\uC5D0\uC11C \uBCFC\uB968 \uC57D, \uC911, \uAC15\uC73C\uB85C \uC18C\uB9AC\uAC00 \uB0AC\uC5B4\uC694. \uC18C\uB9AC\uAC00 \uC798 \uB4E4\uB838\uACE0 \uC9C0\uC9C0\uC9C1, \uB5A8\uB9BC, \uCC22\uC5B4\uC9C0\uB294 \uC18C\uB9AC\uAC00 \uC5C6\uC5C8\uC73C\uBA74 \uC815\uC0C1\uC744 \uB204\uB974\uC138\uC694."
  });
  if (ok === null) return null;
  return {
    ...r,
    status: ok ? "PASS" : "FAIL",
    pass: ok,
    findings: [...r.findings, judged(ok)],
    summary: ok ? "\uC18C\uB9AC \uC815\uC0C1 (\uC5D4\uC9C0\uB2C8\uC5B4 \uD310\uC815)" : "\uC18C\uB9AC \uC774\uC0C1 (\uC5D4\uC9C0\uB2C8\uC5B4 \uD310\uC815)"
  };
}
function problems(t) {
  return testsOf(t).map((x) => ({ x, r: t.results.get(x.id), s: tileState(t.results.get(x.id)) })).filter((o) => o.s === "fail" || o.s === "warn");
}
function toggleDetail(t, id) {
  const old = $("main").querySelector(".more");
  if (t.open === id) {
    t.open = null;
    old?.classList.remove("show");
    setTimeout(render, 280);
    return;
  }
  t.open = id;
  t.slide = true;
  render();
}
function placeDetail(t, slide) {
  const grid = $("main").querySelector(".grid"), tiles = [...grid.querySelectorAll(".tile")];
  const at = tiles.find((b) => b.dataset.id === t.open);
  if (!at) return;
  const rowEnd = tiles.filter((b) => b.offsetTop === at.offsetTop).at(-1);
  const box = document.createElement("div");
  box.className = "more" + (slide ? "" : " show");
  box.innerHTML = `<div>${detailHtml(t, t.open)}</div>`;
  rowEnd.after(box);
  box.querySelector(".x").onclick = () => toggleDetail(t, t.open);
  const again = box.querySelector(".again");
  if (again) again.onclick = () => rerun(t, t.open);
  if (slide) {
    requestAnimationFrame(() => requestAnimationFrame(() => box.classList.add("show")));
    setTimeout(() => box.scrollIntoView({ block: "nearest", behavior: "smooth" }), 300);
  }
}
function detailHtml(t, id) {
  const x = testsOf(t).find((y) => y.id === id), r = t.results.get(id);
  const s = r && !r.running ? r.status : null;
  return `<div class="mi"><div class="mh"><h3>${esc(x.name)}</h3>${s ? `<span class="chip" data-s="${chipState(s)}">${esc(STATUS_KO[s] ?? s)}</span>` : ""}
      <span class="sp"></span>${r && !r.running && !t.view ? `<button class="btn again" ${t.running || t.gone ? "disabled" : ""}>\uC774 \uD56D\uBAA9\uB9CC \uB2E4\uC2DC</button>` : ""}<button class="x">\uC811\uAE30</button></div>
    <p class="note">${esc(x.description)}</p>
    ${(t.reruns ?? []).filter((z) => z.id === id).map((z) => `<p class="note">\uB2E4\uC2DC \uAC80\uC0AC\uD568 ${esc(new Date(z.at).toLocaleString("ko-KR"))}, \uC55E \uACB0\uACFC ${esc(z.before ? (STATUS_KO[z.before.status] ?? z.before.status) + ", " + z.before.summary : "\uC5C6\uC74C")}</p>`).join("")}
    ${!r ? "<p>\uC544\uC9C1 \uAC80\uC0AC\uD558\uC9C0 \uC54A\uC558\uC5B4\uC694.</p>" : r.running ? "<p>\uAC80\uC0AC\uD558\uACE0 \uC788\uC5B4\uC694.</p>" : `
      <p class="sum"><b>${esc(r.summary)}</b> <span class="note">(${esc(Number(r.sec) || 0)}\uCD08)</span></p>
      <table><thead><tr><th>\uD56D\uBAA9</th><th>\uCE21\uC815\uAC12</th><th>\uD310\uC815</th><th>\uAE30\uC900\uACFC \uC124\uBA85</th></tr></thead><tbody>
      ${(r.findings ?? []).map((f) => `<tr class="${{ FAIL: "bad", ERROR: "bad", WARN: "warn" }[f.status] ?? ""}"><td>${esc(f.label)}</td><td class="v">${esc(f.value)}</td>
        <td><span class="chip" data-s="${chipState(f.status)}">${esc(STATUS_KO[f.status] ?? f.status)}</span></td><td class="n">${esc(f.note)}</td></tr>`).join("")}
      </tbody></table>
      ${r.advice ? `<div class="advice"><b>\uC870\uCE58 \uC548\uB0B4</b><br>${esc(r.advice)}</div>` : ""}
      ${r.trace ? `<pre class="note">${esc(r.trace)}</pre>` : ""}`}</div>`;
}
function tabletHtml(t) {
  const v = verdictOf(t);
  const bad = testsOf(t).filter((x) => ["fail", "warn"].includes(tileState(t.results.get(x.id)))).map((x) => x.name);
  const bg = { pass: "#14894a", fail: "#d4351c", warn: "#c98a00" }[v] ?? "#555";
  const title = v === "pass" ? "\u2713 \uD1B5\uACFC" : "\u2717 \uBD88\uD569\uACA9";
  return `<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<style>html,body{margin:0;height:100%;font-family:sans-serif;background:${bg};color:#fff}
.b{display:flex;flex-direction:column;align-items:center;justify-content:center;height:100%;gap:3vh;text-align:center;padding:0 6vw}
.t{font-size:12vw;font-weight:800}.s{font-size:5vw;font-weight:700;letter-spacing:.04em}
ul{list-style:none;padding:0;margin:0;font-size:4.6vw;line-height:1.5}.h{font-size:3.6vw;opacity:.85;margin-top:4vh}</style></head>
<body><div class="b"><div class="t">${title}</div><div class="s">${esc(t.p.serial)}</div>
${t.mismatch ? `<div class="s">\uC77C\uB828\uBC88\uD638 \uB2E4\uB984, \uAC01\uC778 ${esc(t.housing)}</div>` : ""}
${bad.length ? `<ul>${bad.map((n) => `<li>${esc(n)}</li>`).join("")}</ul>` : "<div>\uBAA8\uB4E0 \uD56D\uBAA9 \uD1B5\uACFC</div>"}
<div class="h">\uD654\uBA74\uC744 \uB204\uB974\uBA74 \uD14C\uC2A4\uD2B8 \uBAA8\uB4DC\uB85C \uC774\uB3D9\uD574\uC694</div></div></body></html>`;
}
var b64 = (html) => {
  let bin = "";
  for (const b of new TextEncoder().encode(html)) bin += String.fromCharCode(b);
  return btoa(bin);
};
async function openHtml(p, html) {
  await p.sh("input keyevent KEYCODE_WAKEUP");
  await p.sh("wm dismiss-keyguard");
  await p.sh("am force-stop com.android.htmlviewer");
  await p.sh(`am start -W -n com.android.htmlviewer/.HTMLViewerActivity -a android.intent.action.VIEW -d 'data:text/html;charset=utf-8;base64,${b64(html)}'`, 3e4);
  await new Promise((r) => setTimeout(r, 1500));
  await p.sh("cmd statusbar collapse");
}
async function serveToTablet(p, html, port = 8790) {
  const enc = new TextEncoder();
  const addr = await p.adb.reverse.add(`tcp:${port}`, (socket) => {
    void (async () => {
      try {
        const reader = socket.readable.getReader();
        let req = "";
        while (!req.includes("\r\n\r\n")) {
          const { value, done } = await reader.read();
          if (done) break;
          req += new TextDecoder().decode(value);
        }
        (async () => {
          try {
            while (!(await reader.read()).done) ;
          } catch {
          }
        })();
        const body = enc.encode(typeof html === "function" ? html(/^[A-Z]+ (\S+)/.exec(req)?.[1] ?? "/") : html);
        const head = enc.encode(`HTTP/1.1 200 OK\r
Content-Type: text/html; charset=utf-8\r
Content-Length: ${body.length}\r
Cache-Control: no-store\r
Connection: close\r
\r
`);
        const w = socket.writable.getWriter();
        await w.write(head);
        await w.write(body);
        w.releaseLock();
      } catch {
      } finally {
        await socket.close();
      }
    })();
  });
  return { url: `http://localhost:${port}/`, stop: () => p.adb.reverse.remove(addr).catch(() => {
  }) };
}
async function openChrome(p, url) {
  await p.sh("input keyevent KEYCODE_WAKEUP");
  await p.sh("wm dismiss-keyguard");
  await p.sh(`am start -W -n com.android.chrome/com.google.android.apps.chrome.Main -a android.intent.action.VIEW --es com.android.browser.application_id formsdiag -d '${url}'`, 3e4);
}
async function showOnTablet(t) {
  const p = t.p;
  await openHtml(p, tabletHtml(t));
  t.note = "\uD0DC\uBE14\uB9BF \uD654\uBA74\uC744 \uB204\uB974\uBA74 \uD14C\uC2A4\uD2B8 \uBAA8\uB4DC\uB85C \uAC00\uC694";
  render();
  const s = await p.stream("getevent -lt");
  const stop = setTimeout(() => s.kill(), 10 * 60 * 1e3);
  t.tabletStop = () => {
    clearTimeout(stop);
    s.kill();
  };
  let tapped = false;
  try {
    for await (const line of s.lines) if (isTouchDown(line)) {
      tapped = true;
      s.kill();
      break;
    }
  } catch {
  }
  clearTimeout(stop);
  if (!tapped || t.gone || t.running) return;
  t.note = "\uD14C\uC2A4\uD2B8 \uBAA8\uB4DC\uB85C \uAC00\uB294 \uC911";
  render();
  const ok = await itemTest(p, log).catch(() => false);
  t.note = ok ? "\uD14C\uC2A4\uD2B8 \uBAA8\uB4DC Item Test \uD654\uBA74\uC5D0 \uC138\uC6E0\uC5B4\uC694" : "\uD14C\uC2A4\uD2B8 \uBAA8\uB4DC\uB97C \uBABB \uC5F4\uC5C8\uC5B4\uC694";
  render();
}
async function runOne(t, x, next) {
  t.results.set(x.id, { running: true });
  render();
  const r = x.id === "hand.ghost" ? await ghostTest(t, 6e4, next === "hand.touch") : x.id === "hand.touch" ? await touchTest(t) : x.id === "hand.keys" ? await keyTest(t) : x.id === "media.speaker" ? await speakerAsk(t, await runTest(t.p, x.id, log)) : await runTest(t.p, x.id, log);
  if (t.gone || !r) {
    t.results.delete(x.id);
    render();
    return false;
  }
  t.results.set(x.id, { name: x.name, ...r });
  render();
  saveRun(t);
  return true;
}
async function rerun(t, id) {
  const x = TESTS.find((y) => y.id === id);
  if (t.running || t.gone || !x) return;
  t.tabletStop?.();
  if (!t.runId) {
    t.runId = crypto.randomUUID();
    t.startedAt = /* @__PURE__ */ new Date();
    t.reruns = [];
  }
  t.running = true;
  t.note = "";
  const old = t.results.get(id);
  const ok = await runOne(t, x);
  if (!ok && old && !t.gone) t.results.set(id, old);
  if (ok) t.reruns.push({ id, at: (/* @__PURE__ */ new Date()).toISOString(), before: old ? { status: old.status, summary: old.summary } : null });
  t.running = false;
  t.note = t.gone ? "\uAC80\uC0AC \uC911\uC5D0 \uCF00\uC774\uBE14\uC774 \uBE60\uC84C\uC5B4\uC694" : "";
  render();
  saveRun(t);
  if (t.finished && !t.gone) showOnTablet(t).catch((e) => {
    t.note = "\uD0DC\uBE14\uB9BF \uD654\uBA74 \uD45C\uC2DC \uC2E4\uD328: " + e.message;
    render();
  });
}
async function diagnose(t) {
  if (t.running) return;
  t.tabletStop?.();
  t.running = true;
  t.finished = false;
  t.results.clear();
  t.startedAt = /* @__PURE__ */ new Date();
  t.note = "";
  t.runId = crypto.randomUUID();
  t.reruns = [];
  t.saved = "";
  render();
  for (const [i, x] of TESTS.entries()) if (t.gone || !await runOne(t, x, TESTS[i + 1]?.id)) break;
  t.running = false;
  t.finished = !t.gone;
  t.note = t.gone ? "\uC9C4\uB2E8 \uC911\uC5D0 \uCF00\uC774\uBE14\uC774 \uBE60\uC838 \uC9C4\uB2E8\uC744 \uBA48\uCDC4\uC5B4\uC694" : "";
  render();
  saveRun(t);
  if (t.finished) showOnTablet(t).catch((e) => {
    t.note = "\uD0DC\uBE14\uB9BF \uD654\uBA74 \uD45C\uC2DC \uC2E4\uD328: " + e.message;
    render();
  });
}
var norm = (s) => String(s ?? "").toUpperCase().replace(/[^0-9A-Z]/g, "");
var mismatchText = (t) => `\uC77C\uB828\uBC88\uD638\uAC00 \uB2EC\uB77C\uC694. \uD558\uC6B0\uC9D5 \uAC01\uC778 ${t.housing}, \uC2DC\uC2A4\uD15C ${t.p.serial}. \uD558\uC6B0\uC9D5\uC774\uB098 \uBA54\uC778\uBCF4\uB4DC\uAC00 \uBC14\uB00C\uC5C8\uB294\uC9C0 \uD655\uC778\uD558\uC138\uC694.`;
var connOpen = false;
var connecting = false;
var histOpen = false;
var say = (m) => {
  $("cmsg").textContent = m;
};
async function freeDevices() {
  const used = new Set([...tabs].filter(([, t]) => !t.gone).map(([d]) => d.serial));
  return (await grantedDevices().catch(() => [])).filter((d) => !used.has(d.serial));
}
async function renderConnect() {
  const box = $("conn"), show = !histOpen && (connOpen || tabs.size === 0);
  box.hidden = !show;
  $("cclose").hidden = tabs.size === 0;
  if (!show) return;
  const list = await freeDevices(), h = norm($("hsn").value);
  $("clist").innerHTML = list.length ? list.map((d, i) => `<button class="crow ${h && norm(d.serial) === h ? "hit" : ""}" data-i="${i}" ${connecting ? "disabled" : ""}>
      <b>${esc(d.serial)}</b><span>${esc(powerType(d.serial))}</span><i>\uC5F0\uACB0</i></button>`).join("") : `<p class="none">\uAF42\uD600 \uC788\uB294 \uD0DC\uBE14\uB9BF\uC774 \uC5C6\uC5B4\uC694. \uAF42\uC73C\uBA74 \uC5EC\uAE30\uC5D0 \uB098\uC640\uC694.</p>`;
  [...$("clist").querySelectorAll(".crow")].forEach((b) => b.onclick = () => connectTo(list[+b.dataset.i]));
}
async function connectTo(device) {
  const h = norm($("hsn").value);
  if (!h) {
    say("\uD558\uC6B0\uC9D5\uC5D0 \uC0C8\uACA8\uC9C4 \uC77C\uB828\uBC88\uD638\uB97C \uBA3C\uC800 \uC785\uB825\uD558\uC138\uC694");
    $("hsn").focus();
    return;
  }
  if (connecting) return;
  connecting = true;
  say("");
  renderConnect();
  const t = await attach(device, h);
  connecting = false;
  if (t) {
    connOpen = false;
    $("hsn").value = "";
    current = t;
  }
  render();
}
async function connectByTyped() {
  const h = norm($("hsn").value);
  if (!h) {
    say("\uD558\uC6B0\uC9D5\uC5D0 \uC0C8\uACA8\uC9C4 \uC77C\uB828\uBC88\uD638\uB97C \uC785\uB825\uD558\uC138\uC694");
    return;
  }
  const list = await freeDevices(), hit = list.find((d) => norm(d.serial) === h);
  if (hit) return connectTo(hit);
  say(list.length ? `${h} \uD0DC\uBE14\uB9BF\uC774 \uC548 \uBCF4\uC5EC\uC694. \uAC01\uC778\uACFC \uC2DC\uC2A4\uD15C \uC77C\uB828\uBC88\uD638\uAC00 \uB2E4\uB97C \uC218 \uC788\uC5B4\uC694. \uC544\uB798\uC5D0\uC11C \uC9C0\uAE08 \uC9C4\uB2E8\uD560 \uD0DC\uBE14\uB9BF\uC744 \uACE0\uB974\uC138\uC694.` : "\uAF42\uD600 \uC788\uB294 \uD0DC\uBE14\uB9BF\uC774 \uC5C6\uC5B4\uC694. USB \uCF00\uC774\uBE14\uC744 \uD655\uC778\uD558\uC138\uC694.");
  renderConnect();
}
async function attach(device, housing) {
  try {
    const p = await openDevice(device);
    const t = { p, housing, mismatch: norm(housing) !== norm(p.serial), results: /* @__PURE__ */ new Map(), running: false, finished: false, gone: false };
    tabs.set(device, t);
    return t;
  } catch (e) {
    alertBox(explainUsbError(e));
    return null;
  }
}
function alertBox(text) {
  const d = $("detail");
  d.innerHTML = `<div class="dh"><h3>\uC5F0\uACB0 \uC548 \uB428</h3><span class="sp"></span><button class="btn ghost" id="close">\uB2EB\uAE30</button></div><div class="db"><p>${esc(text)}</p></div>`;
  d.querySelector("#close").onclick = () => d.close();
  d.showModal();
}
navigator.usb?.addEventListener("disconnect", (e) => {
  for (const [dev, t] of tabs) {
    if (dev.raw !== e.device) continue;
    t.gone = true;
    t.ask?.done(null);
    if (!t.running && !t.finished) tabs.delete(dev);
    if (current === t && !tabs.has(dev)) current = [...tabs.values()][0] ?? null;
  }
  render();
});
navigator.usb?.addEventListener("connect", async () => {
  await new Promise((r) => setTimeout(r, 1500));
  for (const d of await freeDevices()) {
    const old = [...tabs].find(([o, t2]) => t2.gone && o.serial === d.serial);
    if (!old) continue;
    const t = await attach(d, old[1].housing);
    if (t) {
      tabs.delete(old[0]);
      if (current === old[1]) current = t;
    }
  }
  render();
});
var VERDICT_KO = { pass: "\uD1B5\uACFC", fail: "\uBD88\uD569\uACA9", warn: "\uD655\uC778 \uD544\uC694", stopped: "\uC911\uAC04\uC5D0 \uBA48\uCDA4", run: "\uB05D\uB098\uC9C0 \uC54A\uC74C", idle: "\uB05D\uB098\uC9C0 \uC54A\uC74C" };
async function findRuns() {
  const sn = norm($("qsn").value);
  $("qmsg").textContent = sn ? "\uCC3E\uB294 \uC911" : "\uC77C\uB828\uBC88\uD638\uB97C \uC785\uB825\uD558\uC138\uC694";
  $("qlist").innerHTML = "";
  if (!sn) return;
  try {
    const { runs } = await api("/runs?sn=" + encodeURIComponent(sn));
    $("qmsg").textContent = runs.length ? "" : "\uC774 \uC77C\uB828\uBC88\uD638\uB85C \uB0A8\uC740 \uC9C4\uB2E8\uC774 \uC5C6\uC5B4\uC694";
    $("qlist").innerHTML = runs.map((r, i) => `<button class="crow" data-i="${i}" data-v="${esc(r.verdict)}"><b>${esc(new Date(r.started_at).toLocaleString("ko-KR"))}</b>
      <span>${esc(r.model)}, \uC2DC\uC2A4\uD15C ${esc(r.serial)}, \uAC01\uC778 ${esc(r.housing)}${r.mismatch ? ", \uC77C\uB828\uBC88\uD638 \uB2E4\uB984" : ""}${r.engineer ? ", " + esc(r.engineer) : ""}</span><i>${esc(VERDICT_KO[r.verdict] ?? r.verdict)}</i></button>`).join("");
    [...$("qlist").querySelectorAll(".crow")].forEach((b) => b.onclick = () => openRun(runs[+b.dataset.i].id));
  } catch (e) {
    $("qmsg").textContent = e.message;
  }
}
async function openRun(id) {
  const key = "run:" + id;
  try {
    if (!tabs.has(key)) {
      const r = await api("/runs/" + id), done = ["pass", "fail", "warn"].includes(r.verdict);
      const okId = (v) => typeof v === "string" && /^[a-z0-9_.]{1,40}$/.test(v);
      r.data.tests = (r.data.tests ?? []).filter((x) => okId(x?.id));
      r.data.results = (r.data.results ?? []).filter((e) => Array.isArray(e) && okId(e[0]) && e[1] && typeof e[1] === "object");
      tabs.set(key, {
        view: true,
        runId: id,
        p: { model: r.model, serial: r.serial },
        housing: r.housing,
        mismatch: !!r.mismatch,
        engineer: r.engineer,
        tests: r.data.tests,
        results: new Map(r.data.results),
        reruns: r.data.reruns,
        startedAt: new Date(r.started_at),
        finished: done,
        gone: !done,
        running: false
      });
    }
    current = tabs.get(key);
    histOpen = false;
    render();
  } catch (e) {
    $("qmsg").textContent = e.message;
  }
}
function closeView(t) {
  for (const [k, v] of tabs) if (v === t) tabs.delete(k);
  current = [...tabs.values()][0] ?? null;
  render();
}
function renderHist() {
  $("histp").hidden = !histOpen;
  $("dkeyst").textContent = diagKey() ? "\uC774 PC\uC5D0 \uC9C4\uB2E8 \uD0A4\uAC00 \uB4E4\uC5B4 \uC788\uC5B4\uC694" : "\uC9C4\uB2E8 \uD0A4\uAC00 \uC5C6\uC5B4\uC694. \uBC1B\uC740 \uD0A4\uB97C \uB123\uC5B4 \uC8FC\uC138\uC694";
}
$("hist").onclick = () => {
  histOpen = true;
  connOpen = false;
  render();
  $("qsn").focus();
};
$("hclose").onclick = () => {
  histOpen = false;
  render();
};
$("qgo").onclick = findRuns;
$("qsn").onkeydown = (e) => {
  if (e.key === "Enter") findRuns();
};
$("dkeysave").onclick = () => {
  const v = $("dkey").value.trim();
  if (v) localStorage.setItem("diag_key", v);
  $("dkey").value = "";
  renderHist();
};
$("add").onclick = () => {
  connOpen = true;
  histOpen = false;
  say("");
  render();
  $("hsn").focus();
};
$("hgo").onclick = connectByTyped;
$("cclose").onclick = () => {
  connOpen = false;
  render();
};
$("hsn").onkeydown = (e) => {
  if (e.key === "Enter") connectByTyped();
};
$("hsn").oninput = () => {
  say("");
  renderConnect();
};
$("other").onclick = async () => {
  if (!norm($("hsn").value)) {
    say("\uD558\uC6B0\uC9D5\uC5D0 \uC0C8\uACA8\uC9C4 \uC77C\uB828\uBC88\uD638\uB97C \uBA3C\uC800 \uC785\uB825\uD558\uC138\uC694");
    $("hsn").focus();
    return;
  }
  try {
    const d = await pickDevice();
    if (d) await connectTo(d);
  } catch (e) {
    alertBox(explainUsbError(e));
  }
};
(async () => {
  render();
  TESTS = await listTests(log);
  const sp = TESTS.findIndex((x) => x.id === "media.speaker");
  TESTS.splice(sp < 0 ? TESTS.length : sp, 0, ...HAND);
  render();
  $("hsn").focus();
})();
window.D = { tabs, diagnose, render, showOnTablet, touchTest, keyTest, ghostTest, parseInputDevices };
