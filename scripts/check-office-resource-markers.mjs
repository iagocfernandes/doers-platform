import assert from 'node:assert/strict';
import * as THREE from '../dist/vendor/three.js';
import {createOfficeScene} from '../dist/office-3d-scene.js';
import {mountOfficeResourceMarkers} from '../dist/office-resource-markers.js';
import {officeCameraFrame,officePickTarget} from '../dist/office-3d.js';
const {JSDOM}=await import(process.env.DOERS_UI_DOM_MODULE||'jsdom');
const office=createOfficeScene(THREE),scene=new THREE.Scene();scene.add(office.group);
const dom=new JSDOM('<button id="outside">Outside</button><main id="stage"></main>',{pretendToBeVisual:true}),stage=dom.window.document.querySelector('#stage'),opened=[];
const markers=mountOfficeResourceMarkers(stage,{scene,office,onOpen:(id,button)=>opened.push([id,button])});
const camera=new THREE.OrthographicCamera(-10,10,8,-8,.1,120),center=new THREE.Vector3(18,.7,15);camera.position.copy(center).add(new THREE.Vector3(16,17.6,17));camera.lookAt(center);camera.updateMatrixWorld();const inverse=camera.quaternion.clone().invert(),corners=[];for(const x of [0,36])for(const y of [office.bounds.minY,office.bounds.maxY])for(const z of [0,30])corners.push(new THREE.Vector3(x,y,z).sub(center).applyQuaternion(inverse));Object.assign(camera,officeCameraFrame(1470,900,corners));camera.updateProjectionMatrix();
try{
 markers.setEnabled(true);markers.project(camera,1470,900);const buttons=[...stage.querySelectorAll('[data-office-landmark]')],outlines=scene.children.filter(node=>node.type==='Box3Helper');assert.equal(buttons.length,4);assert.equal(outlines.length,4);assert(buttons.every(button=>!button.hidden));assert.deepEqual(buttons.map(button=>button.dataset.officeLandmark),['work','processes','team','meeting']);assert(buttons.every(button=>!button.classList.contains('is-active')),'resting map has no active labels');
 buttons[0].focus();assert(buttons[0].classList.contains('is-active'));assert.equal(outlines.filter(line=>line.visible).length,1);buttons[1].focus();assert(!buttons[0].classList.contains('is-active'));assert(buttons[1].classList.contains('is-active'));assert.equal(outlines.filter(line=>line.visible).length,1);
 buttons[1].click();assert.deepEqual(opened.map(row=>row[0]),['processes']);assert.equal(opened[0][1],buttons[1]);dom.window.document.querySelector('#outside').focus();markers.hover('work');assert(buttons[0].classList.contains('is-active'));markers.hover('processes');assert(!buttons[0].classList.contains('is-active'));assert(buttons[1].classList.contains('is-active'));
 // Highlight helpers are visual only and cannot intercept furniture picking.
 assert(outlines.every(line=>line.userData.pickThrough));const point=office.mapPoint(7.55,.9),ray=new THREE.Raycaster(new THREE.Vector3(point.x,.89,point.z),new THREE.Vector3(0,0,-1),0,2);scene.updateMatrixWorld(true);assert.deepEqual(officePickTarget(ray.intersectObjects(scene.children,true)),{resource:'work'});
 markers.hover('team');assert(buttons[2].classList.contains('is-active'));markers.hover('meeting');assert(buttons[3].classList.contains('is-active'));markers.hover('');await new Promise(resolve=>dom.window.setTimeout(resolve,130));assert(buttons.every(button=>!button.classList.contains('is-active')),'moving away clears every contextual action');
 markers.setEnabled(false);assert(stage.querySelector('.ol3d-resources').hidden);assert(outlines.every(line=>!line.visible));markers.destroy();markers.destroy();assert.equal(stage.children.length,0);assert.equal(scene.children.filter(node=>node.type==='Box3Helper').length,0);
 console.log('PASS contextual landmarks: resting/leave cleanup, projection, single hover/focus target, resource callback, nonblocking highlight geometry, view toggle and idempotent disposal');
}finally{markers.destroy();office.dispose();dom.window.close();}
