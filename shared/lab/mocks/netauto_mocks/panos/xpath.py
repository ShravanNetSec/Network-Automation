"""The small subset of XPath that the PAN-OS config API actually uses.

PAN-OS xpaths are absolute paths built from ``tag`` or ``tag[@name='value']``
segments, for example::

    /config/devices/entry[@name='localhost.localdomain']/vsys/entry[@name='vsys1']/address

This module parses those paths and implements get/set/edit/delete with the
same merge semantics as PAN-OS:

* **set** merges the element's *children* into the node at xpath (creating
  the path); ``<member>`` lists are unioned.
* **edit** replaces the node at xpath with the element (the element's root
  must be the xpath's last segment).
* **delete** removes the node.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass
from xml.etree.ElementTree import Element, SubElement

_SEG = re.compile(r"^(?P<tag>[A-Za-z0-9_\-.]+)(?:\[@name=(?P<q>['\"])(?P<name>.*?)(?P=q)\])?$")


class XPathError(ValueError):
    pass


@dataclass(frozen=True)
class Segment:
    tag: str
    name: str | None = None

    def matches(self, el: Element) -> bool:
        return el.tag == self.tag and (self.name is None or el.get("name") == self.name)


def split(xpath: str) -> list[Segment]:
    """Split an absolute xpath into segments, excluding the leading ``config``."""
    if not xpath.startswith("/"):
        raise XPathError("xpath must be absolute")
    raw: list[str] = []
    buf, depth = "", 0
    for ch in xpath[1:]:
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
        if ch == "/" and depth == 0:
            raw.append(buf)
            buf = ""
        else:
            buf += ch
    raw.append(buf)
    segs = []
    for part in raw:
        m = _SEG.match(part)
        if not m:
            raise XPathError(f"unsupported xpath segment {part!r}")
        segs.append(Segment(m["tag"], m["name"]))
    if not segs or segs[0] != Segment("config"):
        raise XPathError("xpath must start with /config")
    return segs[1:]


def find(root: Element, segs: list[Segment]) -> Element | None:
    node = root
    for seg in segs:
        nxt = next((c for c in node if seg.matches(c)), None)
        if nxt is None:
            return None
        node = nxt
    return node


def find_parent(root: Element, segs: list[Segment]) -> tuple[Element | None, Element | None]:
    if not segs:
        return None, root
    parent = find(root, segs[:-1])
    if parent is None:
        return None, None
    return parent, next((c for c in parent if segs[-1].matches(c)), None)


def ensure(root: Element, segs: list[Segment]) -> Element:
    node = root
    for seg in segs:
        nxt = next((c for c in node if seg.matches(c)), None)
        if nxt is None:
            nxt = SubElement(node, seg.tag)
            if seg.name is not None:
                nxt.set("name", seg.name)
        node = nxt
    return node


def merge(target: Element, fragment: Element) -> None:
    """Merge *fragment*'s children into *target* using PAN-OS ``set`` semantics."""
    for child in fragment:
        if child.tag == "member":
            if not any(m.tag == "member" and m.text == child.text for m in target):
                target.append(copy.deepcopy(child))
            continue
        name = child.get("name")
        existing = next(
            (c for c in target if c.tag == child.tag and c.get("name") == name),
            None,
        )
        if existing is None:
            target.append(copy.deepcopy(child))
        elif len(child):
            merge(existing, child)
        else:
            existing.text = child.text


def set_(root: Element, xpath: str, element: Element) -> None:
    """``element`` is a wrapper whose children get merged (as PAN sends a fragment)."""
    merge(ensure(root, split(xpath)), element)


def edit(root: Element, xpath: str, element: Element) -> None:
    segs = split(xpath)
    if not segs:
        raise XPathError("cannot edit /config")
    last = segs[-1]
    if element.tag != last.tag or (last.name is not None and element.get("name") != last.name):
        raise XPathError("edit element must match the last xpath segment")
    parent = ensure(root, segs[:-1])
    existing = next((c for c in parent if last.matches(c)), None)
    new = copy.deepcopy(element)
    if existing is None:
        parent.append(new)
    else:
        idx = list(parent).index(existing)
        parent.remove(existing)
        parent.insert(idx, new)


def delete(root: Element, xpath: str) -> bool:
    segs = split(xpath)
    parent, node = find_parent(root, segs)
    if parent is None or node is None:
        return False
    parent.remove(node)
    return True


def get(root: Element, xpath: str) -> Element | None:
    return find(root, split(xpath))


# ----------------------------------------------------------- XML <-> REST JSON
def to_json(el: Element) -> object:
    """Convert a PAN-OS XML element to the JSON shape the REST API returns."""
    children = list(el)
    if not children:
        return el.text or ""
    if all(c.tag == "member" for c in children):
        return {"member": [c.text or "" for c in children]}
    out: dict[str, object] = {}
    for c in children:
        if c.get("name") is not None:
            item = to_json(c)
            item = item if isinstance(item, dict) else {}
            entry = {"@name": c.get("name"), **item}
            out.setdefault(c.tag, [])
            lst = out[c.tag]
            assert isinstance(lst, list)
            lst.append(entry)
        else:
            out[c.tag] = to_json(c)
    return out


def from_json(tag: str, data: object) -> Element:
    """Inverse of :func:`to_json` for a single REST ``entry`` object."""
    el = Element(tag)
    if isinstance(data, dict):
        for k, v in data.items():
            if k == "@name":
                el.set("name", str(v))
            elif k.startswith("@"):
                continue  # @location, @vsys etc. are read-only REST metadata
            elif k == "member" and isinstance(v, list):
                for m in v:
                    SubElement(el, "member").text = str(m)
            elif isinstance(v, list):
                for item in v:
                    el.append(from_json(k, item))
            else:
                el.append(from_json(k, v))
    else:
        el.text = str(data)
    return el
